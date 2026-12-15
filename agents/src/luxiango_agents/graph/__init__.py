import asyncio
import json
import logging
import time
from typing import Annotated, TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from ..config import Settings
from ..errors import ChatError
from ..events import BusinessEvent
from ..prompts import ANSWER_PROMPT, SYSTEM_PROMPT
from ..schemas import ChatRequest
from ..tools import TravelSearchInput
from ..usage import record_search, token_usage_callback
from ..human_schema import HumanInputRequest
from ..providers.web import WebSearchProvider
from .search import capability_hint, evidence_selection, fallback_request, resolve_date
from .human import InputRequired, PendingInputs, submission_summary, validate_submission

logger = logging.getLogger("luxiango.search")


# 每个线程只保存通用交互与执行状态，不保存固定的城市、起终点或偏好表单。
class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls: int
    planning_steps: int
    next_step: str
    pending_input: dict | None
    unanswered_calls: list[dict]
    web_requests: list[dict]
    evidence: list[dict]
    search_calls: int
    search_seconds: float
    has_traffic_facts: bool
    search_failure: str


class ChatGraph:
    # Agent 通过结构化工具调用自主决定是否追问；图仅验证协议并执行暂停或业务调用。
    def __init__(self, model, tools: list, settings: Settings, web_provider: WebSearchProvider | None = None):
        planner = model.bind_tools(tools)
        tool_map = {tool.name: tool for tool in tools}
        human_tool = tool_map.get("request_human_input")
        # 最终组织回复时也可能发现缺失信息；仍允许请求确认，但不再开放其他业务工具。
        answer_model = model.bind_tools([human_tool]) if human_tool is not None else model

        async def plan(state: State):
            steps = state.get("planning_steps", 0)
            if steps >= settings.max_planning_steps:
                raise ChatError("PLANNING_LIMIT", "Agent 连续规划未能完成，请重新发送需求。")
            messages = state["messages"]
            latest = next((message.content for message in reversed(messages) if isinstance(message, HumanMessage)), "")
            hint = capability_hint(latest) if isinstance(latest, str) else None
            if hint:
                messages = [*messages, SystemMessage(content=f"能力提示：{hint} 类信息优先联网参考。是否还需要用户补充或确认，由你根据全部上下文决定；需要时调用 request_human_input。")]
            result = await planner.ainvoke(messages)
            return {"messages": [result], "planning_steps": steps + 1,
                    "next_step": "gate" if result.tool_calls else "answer"}

        async def gate(state: State):
            calls = state["messages"][-1].tool_calls
            asks = [call for call in calls if call["name"] == "request_human_input"]
            if asks:
                try:
                    if len(asks) != 1:
                        raise ValueError("一次只能发起一个人机交互请求")
                    pending = HumanInputRequest.model_validate(asks[0]["args"]).pending()
                    pending["tool_call_id"] = asks[0]["id"]
                except (ValidationError, ValueError):
                    # 格式错误交给 Agent 在预算内修正，绝不退回预置业务表单。
                    results = [ToolMessage(tool_call_id=call["id"], content=json.dumps({
                        "status": "invalid_arguments", "message": "人机交互结构无效：只发起一个 request_human_input，使用支持的控件、唯一字段和有效选项，条件项只能依赖前面的单选。其他调用未执行。"}, ensure_ascii=False)) for call in calls]
                    return {"messages": results, "next_step": "plan"}
                # 同批的业务调用全部延后，不能在用户确认之前产生外部副作用。
                return {"pending_input": pending, "unanswered_calls": calls,
                        "web_requests": [], "next_step": "human_input"}
            return {"next_step": "tools"}

        async def human_input(state: State):
            pending = state["pending_input"]
            # interrupt 恢复会重放节点，中断前只读取状态，不执行外部查询。
            reply = interrupt(pending)
            structured = isinstance(reply, dict)
            values = reply["values"] if structured else None
            summary = submission_summary(pending, values) if structured else reply
            public = [message for message in state["messages"] if isinstance(message, HumanMessage)
                      or isinstance(message, AIMessage) and not message.tool_calls]
            if (len(public) + 2 > settings.max_history_messages + 1
                    or sum(len(message.content) for message in public) + len(summary) + len(pending["question"])
                    > settings.max_context_chars):
                raise ChatError("CONTEXT_LIMIT", "本次信息确认已超出上下文限制，请新建对话重新描述需求。")
            result = {"status": "submitted" if structured else "replied", "text": summary,
                      "fields": pending["card"]["fields"]}
            if structured:
                result["values"] = values  # 保留数组等类型，不能只把人类可读摘要交还模型。
            messages = [ToolMessage(tool_call_id=call["id"], content=json.dumps(result if call["id"] == pending["tool_call_id"] else {
                "status": "skipped", "message": "等待用户确认期间未执行，请根据确认结果重新决定。"}, ensure_ascii=False))
                for call in state["unanswered_calls"]]
            messages.extend([AIMessage(content=pending["question"]), HumanMessage(content=summary)])
            # 用户回复后重新由 Agent 决定下一步，可以继续追问、调用任意业务工具或直接回答。
            # 用户提供新信息即开始新一轮执行；不能把此前的确认、查询和修正次数持续累计。
            return {"messages": messages, "pending_input": None, "unanswered_calls": [], "next_step": "plan",
                    "tool_calls": 0, "planning_steps": 0, "search_calls": 0, "search_seconds": 0}

        async def execute_tools(state: State):
            calls = state["messages"][-1].tool_calls
            results = []
            route_finished = False
            needs_planning = False
            web_requests = list(state["web_requests"])
            has_facts = state["has_traffic_facts"]
            count = state["tool_calls"]
            for call in calls:
                if route_finished and (needs_planning or call["name"] != "search_travel"):
                    results.append(ToolMessage(content='{"status":"skipped","message":"先处理已有规划结果，再决定是否需要其他查询。"}', tool_call_id=call["id"]))
                    continue
                selected = tool_map.get(call["name"])
                if selected is None:
                    raise ChatError("INVALID_TOOL_CALL", "无法执行该查询，请换一种描述。")
                args = call["args"]
                try:
                    # 先校验再扣额度：未执行、被跳过或缺参数的调用不消耗业务查询次数。
                    if hasattr(selected.args_schema, "model_validate"):
                        args = selected.args_schema.model_validate(args).model_dump()
                    if count >= settings.max_tool_calls:
                        raise ChatError("TOOL_LIMIT", "本轮业务查询次数已达上限，请缩小查询范围后重试。")
                    count += 1
                    if call["name"] == "search_travel":
                        args = TravelSearchInput.model_validate(args).model_dump()
                        args["travel_date"] = resolve_date(args["travel_date"])
                        value = {"status": "search_required"}
                        web_requests.append({**args, "reason": "unsupported" if args["topic"] in {
                            "intercity", "future_route", "schedule", "fare", "disruption"} else "travel_information"})
                    else:
                        value = await selected.ainvoke(args)
                except ValidationError as exc:
                    # 这里只返回工具参数问题；是否转成人机交互及追问内容仍由 Agent 决定。
                    value = {"status": "invalid_arguments", "fields": [".".join(map(str, error["loc"])) for error in exc.errors()],
                             "message": "工具参数不完整或无效。请结合已有上下文修正；确需用户确认时调用 request_human_input。"}
                except ChatError as exc:
                    if exc.code == "INVALID_TOOL_CALL":
                        value = {"status": "invalid_arguments", "message": exc.message}
                    elif exc.code == "TRANSIT_UNAVAILABLE" and settings.web_search_enabled:
                        value = {"status": "unavailable", "message": exc.message}
                    else:
                        raise
                if not isinstance(value, dict):
                    value = {"status": "ok", "content": value}
                if value.get("status") in {"no_coverage", "empty", "no_routes", "unavailable"} or value.get("reason") == "place_not_found":
                    web_requests.append(fallback_request(call, args, value))
                if call["name"] != "search_travel" and (value.get("status") in {"ok", "same_place"}
                        or any(value.get(key) for key in ("cities", "lines", "stations", "pois", "plans"))):
                    has_facts = True
                results.append(ToolMessage(content=json.dumps(value, ensure_ascii=False), tool_call_id=call["id"]))
                route_finished = route_finished or call["name"] == "plan_transit_route"
                if value.get("status") == "invalid_arguments" or value.get("status") == "needs_clarification" and value.get("reason") != "place_not_found":
                    needs_planning = True
            return {"messages": results, "tool_calls": count, "web_requests": web_requests, "has_traffic_facts": has_facts,
                    "next_step": "plan" if needs_planning else "web_search" if web_requests else "answer" if route_finished else "plan"}

        async def web_search(state: State):
            # 搜索关闭时明确告知，不调用搜索 API 或让模型伪造检索结果。
            if not settings.web_search_enabled or web_provider is None:
                return {"search_failure": "联网搜索尚未启用；不能核实相关网页信息。", "web_requests": []}
            from langgraph.config import get_stream_writer
            writer = get_stream_writer()
            writer(BusinessEvent("status", {"stage": "web_search", "message": "正在联网查询"}))
            domains = [domain.strip().lower() for domain in settings.web_search_official_domains.split(",") if domain.strip()]
            items = list(state["evidence"])
            calls, spent = state["search_calls"], state["search_seconds"]
            failure = ""
            for request in state["web_requests"]:
                started = time.monotonic()
                error_code = ""
                request_started_calls = calls
                request_items = []
                try:
                    query = " ".join(dict.fromkeys(str(request.get(key, "")).strip() for key in
                        ("city", "origin", "destination", "travel_date", "query") if request.get(key)))[:600]
                    freshness = "oneWeek" if request["topic"] == "disruption" else "noLimit"
                    for attempt in range(2):
                        # 同时扣除本轮累计次数和时间；第二次只用于改写或放宽检索范围。
                        remaining = settings.web_search_budget_seconds - spent - (time.monotonic() - started)
                        if calls >= settings.web_search_max_calls or remaining <= 0:
                            failure = "本轮联网查询预算已用尽，部分信息未核实。"
                            break
                        calls += 1
                        selected_domains = domains if attempt == 0 and request["topic"] not in {"guide", "attraction", "nearby"} else []
                        async with asyncio.timeout(min(settings.web_search_timeout_seconds, remaining)):
                            # 只在实际发起搜索时计数，不把交通查询、禁用搜索或预算拒绝算作联网次数。
                            record_search()
                            found = await web_provider.search(query if attempt == 0 else query + " 官方 出行信息",
                                freshness=freshness, domains=selected_domains, count=settings.web_search_max_results)
                        eligible = evidence_selection(found, request, domains, settings.web_search_max_results)
                        items.extend(eligible)
                        request_items.extend(eligible)
                        selected = evidence_selection(request_items, {"topic": "other"}, domains, settings.web_search_max_results)
                        if len(selected) >= 2 or any(item["official"] for item in selected):
                            break
                except (ChatError, TimeoutError) as exc:
                    error_code = exc.code if isinstance(exc, ChatError) else "WEB_SEARCH_TIMEOUT"
                    failure = "补充联网查询失败，未核实的信息不能作为已确认事实。"
                    # 已有交通事实或证据时保留它们；完全没有依据时返回可读搜索错误。
                    if not state["has_traffic_facts"] and not items:
                        raise ChatError(error_code, "联网搜索暂时不可用，请稍后重试。") from exc
                finally:
                    elapsed = time.monotonic() - started
                    spent += elapsed
                    logger.info("web_search provider=bocha reason=%s elapsed_ms=%d calls=%d evidence=%d code=%s",
                                request["reason"], int(elapsed * 1000), calls - request_started_calls, len(items), error_code or "ok")
            # 汇总整轮证据后统一编号，避免不同查询都从 [1] 开始而产生引用冲突。
            evidence = evidence_selection(items, {"topic": "other"}, domains, settings.web_search_max_results)
            if evidence:
                writer(BusinessEvent("sources", {"sources": [{key: value for key, value in item.items()
                    if key not in {"summary", "official"}} for item in evidence]}))
                # 来源标识由服务端固定输出，不能依赖模型是否遵守标题要求。
                writer(BusinessEvent("answer_delta", {"content": "联网检索参考\n"}))
            writer(BusinessEvent("status", {"stage": "answer", "message": "正在整理回复"}))
            return {"evidence": evidence, "search_calls": calls, "search_seconds": spent,
                    "search_failure": failure or ("未找到可核实的联网信息，请尝试更明确的城市、地点或日期。" if not evidence else ""), "web_requests": []}

        async def answer(state: State):
            # 明确的服务未配置属于运行状态，直接说明；业务证据不足交给 Agent 继续发起 HITL。
            if (state["search_failure"] and not state["evidence"] and not state["has_traffic_facts"]
                    and (not settings.web_search_enabled or web_provider is None)):
                text = state["search_failure"]
                # 返回的 AIMessage 会进入 messages 流，不能再经 custom 通道发送同一文本。
                return {"messages": [AIMessage(content=text)], "next_step": "done"}
            evidence = []
            if state["evidence"] or state["search_failure"]:
                # 网页摘要放在工具结果角色中，避免将不可信网页内容提升为系统指令。
                evidence_id = uuid4().hex
                evidence = [AIMessage(content="", tool_calls=[{"name": "web_search_evidence", "args": {},
                    "id": evidence_id, "type": "tool_call"}]), ToolMessage(tool_call_id=evidence_id,
                    content=json.dumps({"evidence": state["evidence"], "search_note": state["search_failure"]}, ensure_ascii=False))]
            result = await answer_model.ainvoke([*state["messages"], *evidence, SystemMessage(content=ANSWER_PROMPT)])
            if any(call["name"] != "request_human_input" for call in result.tool_calls):
                raise ChatError("INVALID_TOOL_CALL", "回复阶段只能请求用户确认，请重新发送需求。")
            return {"messages": [result], "next_step": "gate" if result.tool_calls else "done"}

        # 只有最终回答节点的文本对外流出；规划和工具内部消息不会直接暴露给页面。
        builder = StateGraph(State)
        builder.add_node("plan", plan)
        builder.add_node("gate", gate)
        builder.add_node("human_input", human_input)
        builder.add_node("tools", execute_tools)
        builder.add_node("answer", answer)
        builder.add_node("web_search", web_search)
        builder.add_edge("web_search", "answer")
        builder.add_edge(START, "plan")
        builder.add_conditional_edges("plan", lambda state: state["next_step"],
                                      {"gate": "gate", "answer": "answer", "human_input": "human_input"})
        builder.add_conditional_edges("gate", lambda state: state["next_step"], {"tools": "tools", "human_input": "human_input", "plan": "plan"})
        builder.add_conditional_edges("tools", lambda state: state["next_step"],
                                      {"plan": "plan", "answer": "answer", "human_input": "human_input", "web_search": "web_search"})
        builder.add_edge("human_input", "plan")
        builder.add_conditional_edges("answer", lambda state: state["next_step"], {"gate": "gate", "done": END})
        self.checkpointer = InMemorySaver()
        self.graph = builder.compile(checkpointer=self.checkpointer)
        self.settings = settings
        self.pending = PendingInputs(settings.max_pending_inputs, settings.human_input_ttl_seconds,
                                     self.checkpointer.delete_thread)

    async def stream(self, request: ChatRequest):
        self.pending.prune()
        values = None
        if request.resume_token and request.human_input is not None:
            # 先查看并校验，再消费一次性凭据；表单错误可修正后用同一凭据重交。
            thread_id = self.pending.peek(request.resume_token)
            snapshot = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
            if request.human_input.action == "submit":
                values = validate_submission(snapshot.values["pending_input"], request.human_input.values)
            elif request.human_input.values:
                raise ChatError("HITL_VALIDATION", "取消操作不需要填写内容。")
        # 新请求创建独立线程，恢复请求只使用服务端保存的内部线程，不信任客户端线程 ID。
        thread_id = self.pending.claim(request.resume_token) if request.resume_token else uuid4().hex
        paused = False
        messages = [SystemMessage(content=SYSTEM_PROMPT)]
        for message in request.messages:
            cls = HumanMessage if message.role == "user" else AIMessage
            messages.append(cls(content=message.content))
        messages.append(HumanMessage(content=request.message))
        try:
            if request.resume_token and (request.human_input is not None and request.human_input.action == "cancel"
                                        or request.human_input is None and request.message.strip() in {"取消", "取消规划", "不规划了"}):
                yield "已取消本次信息确认。你可以继续描述需求。"
                return
            # 恢复时通过 Command 传回补充信息，不把客户端历史再次加入原图线程。
            input_value = Command(resume={"values": values} if values is not None else request.message) if request.resume_token else {
                "messages": messages, "tool_calls": 0, "planning_steps": 0, "next_step": "plan",
                "pending_input": None, "unanswered_calls": [], "web_requests": [], "evidence": [], "search_calls": 0, "search_seconds": 0,
                "has_traffic_facts": False, "search_failure": "",
            }
            async for mode, payload in self.graph.astream(
                input_value, config={"configurable": {"thread_id": thread_id},
                                     "callbacks": [token_usage_callback],
                                     "recursion_limit": self.settings.max_planning_steps * 3 + 8},
                stream_mode=["messages", "updates", "custom"],
            ):
                if mode == "custom" and isinstance(payload, BusinessEvent):
                    yield payload.data["content"] if payload.name == "answer_delta" else payload
                elif mode == "updates" and "__interrupt__" in payload:
                    # 暴露随机恢复凭据和公开卡片，内部图线程及完整状态不进入 SSE。
                    value = payload["__interrupt__"][0].value
                    token = self.pending.issue(thread_id)
                    paused = True
                    yield InputRequired(value["question"], value["fields"], token, value["card"])
                elif mode == "messages":
                    chunk, metadata = payload
                    if metadata.get("langgraph_node") != "answer":
                        continue
                    # 带人机确认调用的消息不作为普通回答输出，问题统一由 input_required 发出。
                    if getattr(chunk, "tool_calls", None) or getattr(chunk, "tool_call_chunks", None):
                        continue
                    content = chunk.content
                    if isinstance(content, str) and content:
                        yield content
                    elif isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                                yield block["text"]
        finally:
            # 只有真正暂停的线程保留检查点；完成、取消、异常和断线都清理执行状态。
            if not paused:
                await self.checkpointer.adelete_thread(thread_id)
