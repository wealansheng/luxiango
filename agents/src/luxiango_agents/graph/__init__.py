import json
import logging
from typing import Annotated, TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from ..config import Settings
from ..errors import ChatError
from ..events import BusinessEvent
<<<<<<< HEAD
from ..stage_agents import StageAgent
=======
from ..route_event import public_route
from ..prompts import ANSWER_PROMPT, SYSTEM_PROMPT
>>>>>>> dev
from ..schemas import ChatRequest
from ..tool_log import ToolLog, publish
from ..usage import record_tool, token_usage_callback
from ..human_schema import HumanInputRequest
from .routing import route_intent, route_key
from .review import RouteReplyReviewer, feasible_route, safe_route_reply
from .human import InputRequired, PendingInputs, submission_summary, validate_submission

logger = logging.getLogger("luxiango.routing")


# 每个线程只保存通用交互与执行状态，不保存固定的城市、起终点或偏好表单。
class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls: int
    next_step: str
    pending_input: dict | None
    unanswered_calls: list[dict]
<<<<<<< HEAD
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
=======
    route_requested: bool
    route_result: dict | None
    route_notice: str
    map_attempts: list[str]
    draft_reply: str
    reviewed_reply: str
    review_attempts: int
>>>>>>> dev


class ChatGraph:
    # Agent 通过结构化工具调用自主决定是否追问；图仅验证协议并执行暂停或业务调用。
<<<<<<< HEAD
    def __init__(self, model, tools: list, settings: Settings, web_provider: WebSearchProvider | None = None):
        tool_map = {tool.name: tool for tool in tools}
        human_tool = tool_map.get("request_human_input")
        human_tools = [human_tool] if human_tool is not None else []
        self.agents = {name: StageAgent(name, model, tools if name == "plan" else human_tools)
                       for name in ("analyze", "plan", "integrate", "answer")}
=======
    def __init__(self, model, tools: list, settings: Settings,
                 *, reply_reviewer=None):
        planner = model.bind_tools(tools)
        tool_map = {tool.name: tool for tool in tools}
        reply_reviewer = reply_reviewer or RouteReplyReviewer(model)
>>>>>>> dev

        async def invoke_agent(name: str, state: State):
            # 每个角色单独限额，正常四阶段调用不会挤占业务工具或规划额度。
            steps = state["stage_steps"].get(name, 0)
            if steps >= settings.max_planning_steps:
                raise ChatError("PLANNING_LIMIT", "Agent 连续处理未能完成，请重新发送需求。")
            messages = state["messages"]
            latest = next((message.content for message in reversed(messages) if isinstance(message, HumanMessage)), "")
<<<<<<< HEAD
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
=======
            result = await planner.ainvoke(messages)
            return {"messages": [result], "planning_steps": steps + 1,
                    "route_requested": state["route_requested"] or isinstance(latest, str) and route_intent(latest),
                    "next_step": "gate" if result.tool_calls else "answer"}
>>>>>>> dev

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
                    message = "人机交互结构无效：只发起一个 request_human_input，使用支持的控件、唯一字段和有效选项，条件项只能依赖前面的单选。其他调用未执行。"
                    for call in calls:
                        name = str(call.get("name", "unknown"))
                        status = "invalid_arguments" if name == "request_human_input" else "skipped"
                        publish(ToolLog(name, call.get("args")).event(status, result={"status": status, "message": message}))
                    results = [ToolMessage(tool_call_id=call["id"], content=json.dumps({
<<<<<<< HEAD
                        "status": "invalid_arguments", "message": "人机交互结构无效：只发起一个 request_human_input，使用支持的控件、唯一字段和有效选项，条件项只能依赖前面的单选。其他调用未执行。"}, ensure_ascii=False)) for call in calls]
                    return {"messages": results, "next_step": state["active_agent"]}
=======
                        "status": "invalid_arguments", "message": message}, ensure_ascii=False)) for call in calls]
                    return {"messages": results, "next_step": "plan"}
>>>>>>> dev
                # 同批的业务调用全部延后，不能在用户确认之前产生外部副作用。
                record_tool("request_human_input", "human:" + asks[0]["id"])
                publish(ToolLog("request_human_input", asks[0]["args"]).event("ok", result={"status": "waiting_for_user"}))
                return {"pending_input": pending, "unanswered_calls": calls,
<<<<<<< HEAD
                        "web_requests": [], "next_step": "human_input"}
            if any(call["name"] not in self.agents[state["active_agent"]].tool_names for call in calls):
                raise ChatError("INVALID_TOOL_CALL", "当前 Agent 无权执行该查询，请重新发送需求。")
=======
                        "next_step": "human_input"}
>>>>>>> dev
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
<<<<<<< HEAD
            return {"messages": messages, "pending_input": None, "unanswered_calls": [], "next_step": "analyze",
                    "tool_calls": 0, "search_calls": 0, "search_seconds": 0,
                    "analysis": {}, "integration": {}, "stage_steps": {}, "stage_feedback": {}}
=======
            return {"messages": messages, "pending_input": None, "unanswered_calls": [], "next_step": "plan",
                    "tool_calls": 0, "planning_steps": 0,
                    "route_requested": state["route_requested"], "route_result": None, "map_attempts": [],
                    "route_notice": "",
                    "draft_reply": "", "reviewed_reply": "", "review_attempts": 0}
>>>>>>> dev

        async def execute_tools(state: State):
            calls = state["messages"][-1].tool_calls
            results = []
            route_finished = False
            needs_planning = False
            count = state["tool_calls"]
            route_requested, route_result = state["route_requested"], state["route_result"]
            route_notice = state["route_notice"]
            map_attempts = list(state["map_attempts"])
            for call in calls:
                name = str(call.get("name", "unknown"))
                if route_finished:
                    message = "先处理已有规划结果，再决定是否需要其他查询。"
                    results.append(ToolMessage(content=json.dumps({"status": "skipped", "message": message}, ensure_ascii=False), tool_call_id=call["id"]))
                    publish(ToolLog(name, call.get("args")).event("skipped", result={"status": "skipped", "message": message}))
                    continue
                selected = tool_map.get(name)
                if selected is None:
                    message = "无法执行该查询，请换一种描述。"
                    publish(ToolLog(name, call.get("args")).event("error", result={"status": "unavailable", "message": message}, error_code="INVALID_TOOL_CALL"))
                    raise ChatError("INVALID_TOOL_CALL", message)
                args = call["args"]
                log = ToolLog(name, args)
                logged = False
                try:
                    # 先校验再扣额度：未执行、被跳过或缺参数的调用不消耗业务查询次数。
                    if hasattr(selected.args_schema, "model_validate"):
                        args = selected.args_schema.model_validate(args).model_dump()
                    log = ToolLog(name, args)
                    if name in {"plan_transit_route", "plan_map_route"} and route_key(args) in map_attempts:
                        message = "相同地点已经核验，请依据已有结果回答或请求用户补充，不再重复查询。"
                        value = {"status": "already_attempted", "message": message}
                        publish(log.event("skipped", result=value))
                        results.append(ToolMessage(tool_call_id=call["id"], content=json.dumps(value, ensure_ascii=False)))
                        route_finished = True
                        continue
                    if count >= settings.max_tool_calls:
                        message = "本轮业务查询次数已达上限，请缩小查询范围后重试。"
                        publish(log.event("error", result={"status": "unavailable", "message": message}, error_code="TOOL_LIMIT"))
                        raise ChatError("TOOL_LIMIT", message)
                    count += 1
                    value = await selected.ainvoke(args)
                except ValidationError as exc:
                    # 这里只返回工具参数问题；是否转成人机交互及追问内容仍由 Agent 决定。
                    value = {"status": "invalid_arguments", "fields": [".".join(map(str, error["loc"])) for error in exc.errors()],
                             "message": "工具参数不完整或无效。请结合已有上下文修正；确需用户确认时调用 request_human_input。"}
                    publish(log.event("invalid_arguments", result=value))
                    logged = True
                except ChatError as exc:
                    if exc.code == "INVALID_TOOL_CALL":
                        value = {"status": "invalid_arguments", "message": exc.message}
                        publish(log.event("invalid_arguments", result=value, error_code=exc.code))
                    elif exc.code in {"TRANSIT_UNAVAILABLE", "MAP_UNAVAILABLE", "MAP_QUOTA_EXCEEDED"}:
                        value = {"status": "unavailable", "error_code": exc.code, "message": exc.message}
                        publish(log.event("error", result=value, error_code=exc.code))
                    else:
                        publish(log.event("error", result={"status": "error", "message": exc.message}, error_code=exc.code))
                        raise
                    logged = True
                except TimeoutError:
                    if name != "plan_map_route":
                        publish(log.event("error", result={"status": "error", "message": "工具执行超时。"}, error_code="TIMEOUT"))
                        raise
                    value = {"status": "unavailable", "message": "暂时无法核实当前可用的出行路线。"}
                    publish(log.event("error", result=value, error_code="MAP_TIMEOUT"))
                    logged = True
                if not isinstance(value, dict):
                    value = {"status": "ok", "content": value}
                if name in {"plan_transit_route", "plan_map_route"}:
                    route_requested = True
                    if name == "plan_map_route" or "primary_status" in value or "map_fallback" in value:
                        key = route_key(args)
                        if key not in map_attempts:
                            map_attempts.append(key)
                    route_result = feasible_route(value)
                    route_notice = ("起点和终点是同一地点，无需乘坐公共交通。" if value.get("status") == "same_place" else value.get("message", "") if value.get("error_code") in {"MAP_QUOTA_EXCEEDED", "MAP_UNAVAILABLE", "MAP_TIMEOUT"} else "")
                    if route_result is not None:
                        value = route_result
                    if value.get("status") == "ok" and route_result is None:
                        value = {**value, "status": "no_routes", "plans": [],
                                 "message": "暂未查到当前可用的完整路线，不能将停运或信息不完整的方案作为推荐。"}
                if not logged:
                    error_code = value.get("error_code") if isinstance(value.get("error_code"), str) else ""
                    status = ("invalid_arguments" if value.get("status") == "invalid_arguments"
                              else "error" if value.get("status") == "unavailable" or error_code else "ok")
                    publish(log.event(status, result=value, error_code=error_code))
                results.append(ToolMessage(content=json.dumps(value, ensure_ascii=False), tool_call_id=call["id"]))
                route_finished = route_finished or name in {"plan_transit_route", "plan_map_route"}
                if value.get("status") == "invalid_arguments" or value.get("status") == "needs_clarification" and value.get("reason") != "place_not_found":
                    needs_planning = True
<<<<<<< HEAD
            return {"messages": results, "tool_calls": count, "web_requests": web_requests, "has_traffic_facts": has_facts,
                    "next_step": "plan" if needs_planning else "web_search" if web_requests else "integrate" if route_finished else "plan"}
=======
            return {"messages": results, "tool_calls": count, "route_requested": route_requested, "route_result": route_result, "map_attempts": map_attempts,
                    "route_notice": route_notice,
                    "next_step": "plan" if needs_planning else "answer" if route_finished else "plan"}
>>>>>>> dev

        def answer_messages(state: State):
            return [*state["messages"], SystemMessage(content=ANSWER_PROMPT)]

        async def draft_answer(state: State):
            if state["route_requested"] and state["route_result"] is None:
                return {"reviewed_reply": state["route_notice"] or safe_route_reply(None), "next_step": "answer"}
            messages = answer_messages(state)
            if state["route_requested"]:
                messages.append(SystemMessage(content="仅描述本轮已核验的可用路线，逐一核对用户已明确的要求；回复必须说明这是查询时刻的估算方案，不是实时到站保证，不承诺当前一定赶得上。"))
            if state["review_attempts"]:
                messages.append(SystemMessage(content="上一版路线回复未通过可行性检查。仅使用实际返回的当前可用路线，核对用户要求、线路和上下车站，不新增方案，不声称保证实时可乘或按未来时刻规划。"))
            result = await model.ainvoke(messages)
            draft = result.content if isinstance(result.content, str) and not result.tool_calls else ""
            return {"draft_reply": draft, "next_step": "review_answer"}

        async def review_answer(state: State):
            # Draft/review node model chunks stay private; only the final answer node can publish text.
            if state["route_requested"]:
                approved = bool(state["draft_reply"]) and await reply_reviewer.review(
                    state["draft_reply"], state["route_result"], state["messages"], [])
            else:
                approved = bool(state["draft_reply"]) and await reply_reviewer.review_general(
                    state["draft_reply"], state["messages"], [])
            attempts = state["review_attempts"] + 1
            logger.info("route_reply_review attempt=%d approved=%s", attempts, approved)
            if approved:
                return {"review_attempts": attempts, "reviewed_reply": state["draft_reply"], "next_step": "answer"}
            if not state["route_requested"]:
                return {"review_attempts": attempts, "reviewed_reply": "暂时无法核实这条回复中的出行建议，不能将未经路线查询确认的内容作为可行方案推荐。请明确城市、起终点和出发时间后重试。", "next_step": "answer"}
            if attempts < 2:
                return {"review_attempts": attempts, "next_step": "draft_answer"}
            return {"review_attempts": attempts, "route_result": None,
                    "reviewed_reply": "暂时无法确认查询到的方案符合你的出行条件，不能作为可行路线推荐。请补充或调整出发时间、起终点或出行要求后重试。",
                    "next_step": "answer"}

        async def answer(state: State):
<<<<<<< HEAD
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
=======
            if state["route_requested"]:
                route = public_route(state["route_result"]) if state["route_result"] is not None else None
                if route is not None:
                    get_stream_writer()(BusinessEvent("route", route))
            return {"messages": [AIMessage(content=state["reviewed_reply"])]}
>>>>>>> dev

        # 只有最终回答节点的文本对外流出；规划和工具内部消息不会直接暴露给页面。
        builder = StateGraph(State)
        builder.add_node("analyze", analyze)
        builder.add_node("plan", plan)
        builder.add_node("integrate", integrate)
        builder.add_node("gate", gate)
        builder.add_node("human_input", human_input)
        builder.add_node("tools", execute_tools)
        builder.add_node("answer", answer)
<<<<<<< HEAD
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
=======
        builder.add_node("draft_answer", draft_answer)
        builder.add_node("review_answer", review_answer)
        builder.add_conditional_edges("draft_answer", lambda state: state["next_step"],
                                      {"answer": "answer", "review_answer": "review_answer"})
        builder.add_conditional_edges("review_answer", lambda state: state["next_step"],
                                      {"answer": "answer", "draft_answer": "draft_answer"})
        builder.add_edge(START, "plan")
        builder.add_conditional_edges("plan", lambda state: state["next_step"],
                                      {"gate": "gate", "answer": "draft_answer", "human_input": "human_input"})
        builder.add_conditional_edges("gate", lambda state: state["next_step"], {"tools": "tools", "human_input": "human_input", "plan": "plan"})
        builder.add_conditional_edges("tools", lambda state: state["next_step"],
                                      {"plan": "plan", "answer": "draft_answer", "human_input": "human_input"})
        builder.add_edge("human_input", "plan")
        builder.add_edge("answer", END)
>>>>>>> dev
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
<<<<<<< HEAD
                "messages": messages, "tool_calls": 0, "next_step": "analyze",
                "pending_input": None, "unanswered_calls": [], "web_requests": [], "evidence": [], "search_calls": 0, "search_seconds": 0,
                "has_traffic_facts": False, "search_failure": "", "analysis": {}, "integration": {},
                "active_agent": "analyze", "stage_steps": {}, "stage_feedback": {},
=======
                "messages": messages, "tool_calls": 0, "planning_steps": 0, "next_step": "plan",
                "pending_input": None, "unanswered_calls": [],
                "route_requested": False, "route_result": None, "map_attempts": [],
                "route_notice": "",
                "draft_reply": "", "reviewed_reply": "", "review_attempts": 0,
>>>>>>> dev
            }
            async for mode, payload in self.graph.astream(
                input_value, config={"configurable": {"thread_id": thread_id},
                                     "callbacks": [token_usage_callback],
<<<<<<< HEAD
                                     "recursion_limit": self.settings.max_planning_steps * 10 + 16},
=======
                                     "recursion_limit": self.settings.max_planning_steps * 3 + 16},
>>>>>>> dev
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
