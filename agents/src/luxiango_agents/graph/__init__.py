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
from ..stage_agents import StageAgent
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
    next_step: str
    pending_input: dict | None
    unanswered_calls: list[dict]
    web_requests: list[dict]
    evidence: list[dict]
    search_calls: int
    search_seconds: float
    has_traffic_facts: bool
    search_failure: str
    analysis: dict
    integration: dict
    active_agent: str
    stage_steps: dict[str, int]
    stage_feedback: dict[str, list[BaseMessage]]


class ChatGraph:
    # Agent 通过结构化工具调用自主决定是否追问；图仅验证协议并执行暂停或业务调用。
    def __init__(self, model, tools: list, settings: Settings, web_provider: WebSearchProvider | None = None):
        tool_map = {tool.name: tool for tool in tools}
        human_tool = tool_map.get("request_human_input")
        human_tools = [human_tool] if human_tool is not None else []
        self.agents = {name: StageAgent(name, model, tools if name == "plan" else human_tools)
                       for name in ("analyze", "plan", "integrate", "answer")}

        async def invoke_agent(name: str, state: State):
            # 每个角色单独限额，正常四阶段调用不会挤占业务工具或规划额度。
            steps = state["stage_steps"].get(name, 0)
            if steps >= settings.max_planning_steps:
                raise ChatError("PLANNING_LIMIT", "Agent 连续处理未能完成，请重新发送需求。")
            messages = state["messages"]
            latest = next((message.content for message in reversed(messages) if isinstance(message, HumanMessage)), "")
            handoff = {"analysis": state["analysis"], "integration": state["integration"],
                       "evidence": state["evidence"], "search_note": state["search_failure"],
                       "capability_hint": capability_hint(latest) if isinstance(latest, str) else None,
                       "remaining_tool_calls": settings.max_tool_calls - state["tool_calls"],
                       "remaining_search_calls": settings.web_search_max_calls - state["search_calls"]}
            result = await self.agents[name].ainvoke(messages, handoff, state["stage_feedback"].get(name, []))
            return result, {"active_agent": name, "stage_steps": {**state["stage_steps"], name: steps + 1}}

        async def structured_stage(name: str, state: State):
            result, update = await invoke_agent(name, state)
            if any(call["name"] == "request_human_input" for call in result.tool_calls):
                return {**update, "messages": [result], "next_step": "gate"}
            completion_name, schema = self.agents[name].completion
            try:
                if len(result.tool_calls) != 1 or result.tool_calls[0]["name"] != completion_name:
                    raise ValueError("阶段交接必须使用指定结构化工具")
                data = schema.model_validate(result.tool_calls[0]["args"]).model_dump()
                if name == "integrate":
                    ids = {item["id"] for item in state["evidence"]}
                    if any((fact["kind"] == "web" and not fact["source_ids"])
                           or any(identifier not in ids for identifier in fact["source_ids"]) for fact in data["facts"]):
                        raise ValueError("网页事实必须关联已有证据编号")
                    if data["next_action"] == "replan" and not data["reason"].strip():
                        raise ValueError("退回规划需要说明缺少的可查询信息")
            except (ValidationError, ValueError):
                # 修复留在原角色，不把非法交接降级为可用分析或交给其他角色猜测。
                note = f"阶段交接无效，请仅调用 {completion_name} 并满足字段契约；网页事实需已有来源，replan 需 reason。需要用户确认时仅调用 request_human_input。"
                feedback = [result, *[ToolMessage(tool_call_id=call["id"], content=note) for call in result.tool_calls]]
                if not result.tool_calls:
                    feedback.append(SystemMessage(content=note))
                return {**update, "stage_feedback": {**state["stage_feedback"], name: feedback}, "next_step": name}
            key = "analysis" if name == "analyze" else "integration"
            return {**update, key: data, "stage_feedback": {**state["stage_feedback"], name: []},
                    "next_step": "plan" if name == "analyze" or data["next_action"] == "replan" else "answer"}

        async def analyze(state: State):
            return await structured_stage("analyze", state)

        async def integrate(state: State):
            # 配置缺失是确定的运行状态，不需要模型反复确认或伪造证据。
            if (state["search_failure"] and not state["evidence"] and not state["has_traffic_facts"]
                    and (not settings.web_search_enabled or web_provider is None)):
                return {"next_step": "answer"}
            return await structured_stage("integrate", state)

        async def plan(state: State):
            result, update = await invoke_agent("plan", state)
            return {**update, "messages": [result],
                    "next_step": "gate" if result.tool_calls else "integrate"}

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
                    return {"messages": results, "next_step": state["active_agent"]}
                # 同批的业务调用全部延后，不能在用户确认之前产生外部副作用。
                return {"pending_input": pending, "unanswered_calls": calls,
                        "web_requests": [], "next_step": "human_input"}
            if any(call["name"] not in self.agents[state["active_agent"]].tool_names for call in calls):
                raise ChatError("INVALID_TOOL_CALL", "当前 Agent 无权执行该查询，请重新发送需求。")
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
            return {"messages": messages, "pending_input": None, "unanswered_calls": [], "next_step": "analyze",
                    "tool_calls": 0, "search_calls": 0, "search_seconds": 0,
                    "analysis": {}, "integration": {}, "stage_steps": {}, "stage_feedback": {}}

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
                    "next_step": "plan" if needs_planning else "web_search" if web_requests else "integrate" if route_finished else "plan"}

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
            result, update = await invoke_agent("answer", state)
            if any(call["name"] != "request_human_input" for call in result.tool_calls):
                raise ChatError("INVALID_TOOL_CALL", "回复阶段只能请求用户确认，请重新发送需求。")
            return {**update, "messages": [result], "next_step": "gate" if result.tool_calls else "done"}

        # 只有最终回答节点的文本对外流出；规划和工具内部消息不会直接暴露给页面。
        builder = StateGraph(State)
        builder.add_node("analyze", analyze)
        builder.add_node("plan", plan)
        builder.add_node("integrate", integrate)
        builder.add_node("gate", gate)
        builder.add_node("human_input", human_input)
        builder.add_node("tools", execute_tools)
        builder.add_node("answer", answer)
        builder.add_node("web_search", web_search)
        builder.add_edge("web_search", "integrate")
        builder.add_edge(START, "analyze")
        builder.add_conditional_edges("analyze", lambda state: state["next_step"],
                                      {"gate": "gate", "analyze": "analyze", "plan": "plan"})
        builder.add_conditional_edges("plan", lambda state: state["next_step"],
                                      {"gate": "gate", "integrate": "integrate"})
        builder.add_conditional_edges("integrate", lambda state: state["next_step"],
                                      {"gate": "gate", "integrate": "integrate", "plan": "plan", "answer": "answer"})
        builder.add_conditional_edges("gate", lambda state: state["next_step"],
                                      {name: name for name in ("tools", "human_input", "analyze", "plan", "integrate", "answer")})
        builder.add_conditional_edges("tools", lambda state: state["next_step"],
                                      {"plan": "plan", "integrate": "integrate", "web_search": "web_search"})
        builder.add_edge("human_input", "analyze")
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
        messages = []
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
                "messages": messages, "tool_calls": 0, "next_step": "analyze",
                "pending_input": None, "unanswered_calls": [], "web_requests": [], "evidence": [], "search_calls": 0, "search_seconds": 0,
                "has_traffic_facts": False, "search_failure": "", "analysis": {}, "integration": {},
                "active_agent": "analyze", "stage_steps": {}, "stage_feedback": {},
            }
            async for mode, payload in self.graph.astream(
                input_value, config={"configurable": {"thread_id": thread_id},
                                     "callbacks": [token_usage_callback],
                                     "recursion_limit": self.settings.max_planning_steps * 10 + 16},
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
