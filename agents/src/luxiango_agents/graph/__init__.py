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
from ..route_event import public_route
from ..stage_agents import StageAgent
from ..schemas import ChatRequest
from ..tool_log import ToolLog, publish
from ..usage import record_tool, token_usage_callback
from ..tool_policy import ToolPolicy, ROUTE_TOOLS, executing_policy
from ..human_schema import HumanInputRequest
from ..location import executing_location
from ..streaming import text_deltas
from .routing import route_intent, route_key, route_leg_key
from .review import RouteReplyReviewer, feasible_route, safe_route_reply
from .human import InputRequired, PendingInputs, submission_summary, validate_submission, validate_custom_values
from .clarification import named_route, prepare_card, confirmed_inputs, apply_address_hints

logger = logging.getLogger("luxiango.routing")


# 每个线程只保存通用交互与执行状态，不保存固定的城市、起终点或偏好表单。
class State(TypedDict):
    confirmed_inputs: list[dict]
    location: dict | None
    tool_policy: dict | None
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls: int
    next_step: str
    pending_input: dict | None
    unanswered_calls: list[dict]
    analysis: dict
    integration: dict
    active_agent: str
    stage_steps: dict[str, int]
    stage_feedback: dict[str, list[BaseMessage]]
    route_requested: bool
    route_result: dict | None
    route_results: list[dict]
    route_notice: str
    map_attempts: list[str]
    draft_reply: str
    reviewed_reply: str
    review_attempts: int


class ChatGraph:
    # Agent 通过结构化工具调用自主决定是否追问；图仅验证协议并执行暂停或业务调用。
    def __init__(self, model, tools: list, settings: Settings,
                 *, reply_reviewer=None):
        tool_map = {tool.name: tool for tool in tools}
        human_tool = tool_map.get("request_human_input")
        human_tools = [human_tool] if human_tool is not None else []
        self.agents = {name: StageAgent(name, model, tools if name == "plan" else human_tools)
                       for name in ("analyze", "plan", "integrate", "answer")}
        reply_reviewer = reply_reviewer or RouteReplyReviewer(model)

        async def invoke_agent(name: str, state: State):
            # 每个角色单独限额，正常四阶段调用不会挤占业务工具或规划额度。
            steps = state["stage_steps"].get(name, 0)
            if steps >= settings.max_planning_steps:
                raise ChatError("PLANNING_LIMIT", "Agent 连续处理未能完成，请重新发送需求。")
            messages = state["messages"]
            latest = next((message.content for message in reversed(messages) if isinstance(message, HumanMessage)), "")
            handoff = {"analysis": state["analysis"], "integration": state["integration"],
                       "named_route": named_route(messages), "confirmed_inputs": state.get("confirmed_inputs", []),
                       "location_available": bool(state.get("location")),
                       "verified_route": state["route_result"], "route_notice": state["route_notice"],
                       "verified_routes": [item["route"] for item in state.get("route_results", [])],
                       "remaining_tool_calls": settings.max_tool_calls - state["tool_calls"]}
            policy = ToolPolicy.model_validate(state["tool_policy"]) if state.get("tool_policy") else None
            result = await self.agents[name].ainvoke(messages, handoff, state["stage_feedback"].get(name, []), policy)
            return result, {"active_agent": name, "stage_steps": {**state["stage_steps"], name: steps + 1},
                            "route_requested": state["route_requested"] or isinstance(latest, str) and route_intent(latest)}

        async def structured_stage(name: str, state: State):
            result, update = await invoke_agent(name, state)
            if any(call["name"] == "request_human_input" for call in result.tool_calls):
                return {**update, "messages": [result], "next_step": "gate"}
            completion_name, schema = self.agents[name].completion
            try:
                if len(result.tool_calls) != 1 or result.tool_calls[0]["name"] != completion_name:
                    raise ValueError("阶段交接必须使用指定结构化工具")
                data = schema.model_validate(result.tool_calls[0]["args"]).model_dump()
                if name == "integrate" and data["next_action"] == "replan" and not data["reason"].strip():
                    raise ValueError("退回规划需要说明缺少的可查询信息")
            except (ValidationError, ValueError):
                note = f"阶段交接无效，请仅调用 {completion_name} 并满足字段契约；replan 需 reason。需要用户确认时仅调用 request_human_input。"
                feedback = [result, *[ToolMessage(tool_call_id=call["id"], content=note) for call in result.tool_calls]]
                if not result.tool_calls:
                    feedback.append(SystemMessage(content=note))
                return {**update, "stage_feedback": {**state["stage_feedback"], name: feedback}, "next_step": name}
            key = "analysis" if name == "analyze" else "integration"
            return {**update, key: data, "stage_feedback": {**state["stage_feedback"], name: []},
                    "next_step": "plan" if name == "analyze" or data["next_action"] == "replan" else "draft_answer"}

        async def analyze(state: State):
            return await structured_stage("analyze", state)

        async def integrate(state: State):
            return await structured_stage("integrate", state)

        async def plan(state: State):
            result, update = await invoke_agent("plan", state)
            return {**update, "messages": [result], "next_step": "gate" if result.tool_calls else "integrate"}

        async def gate(state: State):
            calls = state["messages"][-1].tool_calls
            policy = ToolPolicy.model_validate(state["tool_policy"]) if state.get("tool_policy") else None
            if policy and any(not policy.enabled(call["name"]) for call in calls):
                raise ChatError("TOOL_DISABLED", "所需查询工具已被停用，请调整需求或联系管理员。")
            asks = [call for call in calls if call["name"] == "request_human_input"]
            if asks:
                try:
                    if len(asks) != 1:
                        raise ValueError("一次只能发起一个人机交互请求")
                    request = HumanInputRequest.model_validate(asks[0]["args"])
                    card, removed = prepare_card(request.card.model_dump(exclude_none=True), state["messages"])
                    if not card["fields"]:
                        note = "起终点名称已在用户原话中提供。不要重复填起点、终点或在查询前索要区位地址；缺城市时只问城市，已有城市时先交规划查询真实地点，再按返回候选让用户选择。"
                        results = [ToolMessage(tool_call_id=call["id"], content=json.dumps({"status": "invalid_arguments", "message": note}, ensure_ascii=False)) for call in calls]
                        return {"messages": results, "next_step": state["active_agent"]}
                    question = "请确认" + "、".join(field["label"] for field in card["fields"]) + "。" if removed else request.question
                    pending = HumanInputRequest.model_validate({"question": question, "card": card}).pending()
                    pending["tool_call_id"] = asks[0]["id"]
                except (ValidationError, ValueError):
                    # 格式错误交给 Agent 在预算内修正，绝不退回预置业务表单。
                    message = "人机交互结构无效：只发起一个 request_human_input，使用支持的控件、唯一字段和有效选项，条件项只能依赖前面的单选。其他调用未执行。"
                    for call in calls:
                        name = str(call.get("name", "unknown"))
                        status = "invalid_arguments" if name == "request_human_input" else "skipped"
                        publish(ToolLog(name, call.get("args")).event(status, result={"status": status, "message": message}))
                    results = [ToolMessage(tool_call_id=call["id"], content=json.dumps({
                        "status": "invalid_arguments", "message": message}, ensure_ascii=False)) for call in calls]
                    return {"messages": results, "next_step": state["active_agent"]}
                # 同批的业务调用全部延后，不能在用户确认之前产生外部副作用。
                record_tool("request_human_input", "human:" + asks[0]["id"])
                publish(ToolLog("request_human_input", {"question": pending["question"], "card": pending["card"]}).event("ok", result={"status": "waiting_for_user"}))
                return {"pending_input": pending, "unanswered_calls": calls,
                        "next_step": "human_input"}
            if any(call["name"] not in self.agents[state["active_agent"]].tool_names for call in calls):
                raise ChatError("INVALID_TOOL_CALL", "当前 Agent 无权执行该查询，请重新发送需求。")
            return {"next_step": "tools"}

        async def human_input(state: State):
            pending = state["pending_input"]
            # interrupt 恢复会重放节点，中断前只读取状态，不执行外部查询。
            reply = interrupt(pending)
            structured = isinstance(reply, dict)
            values = reply["values"] if structured else None
            custom_values = reply.get("custom_values", {}) if structured else {}
            summary = submission_summary(pending, values, custom_values) if structured else reply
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
                if custom_values:
                    result["custom_values"] = custom_values
            inputs = confirmed_inputs(pending, values or {}, custom_values) if structured else []
            messages = [ToolMessage(tool_call_id=call["id"], content=json.dumps(result if call["id"] == pending["tool_call_id"] else {
                "status": "skipped", "message": "等待用户确认期间未执行，请根据确认结果重新决定。"}, ensure_ascii=False))
                for call in state["unanswered_calls"]]
            messages.extend([AIMessage(content=pending["question"]), HumanMessage(content=summary)])
            # 用户回复后重新由 Agent 决定下一步，可以继续追问、调用任意业务工具或直接回答。
            # 用户提供新信息即开始新一轮执行；不能把此前的确认、查询和修正次数持续累计。
            return {"messages": messages, "pending_input": None, "unanswered_calls": [], "next_step": "analyze",
                    "confirmed_inputs": [*state.get("confirmed_inputs", []), *inputs][-24:],
                    "tool_calls": 0, "analysis": {}, "integration": {}, "stage_steps": {}, "stage_feedback": {},
                    "route_requested": state["route_requested"], "route_result": None, "map_attempts": [],
                    "route_notice": "",
                    "draft_reply": "", "reviewed_reply": "", "review_attempts": 0}

        async def execute_tools(state: State):
            calls = state["messages"][-1].tool_calls
            results = []
            route_finished = False
            needs_planning = False
            count = state["tool_calls"]
            route_requested, route_result = state["route_requested"], state["route_result"]
            route_results = list(state.get("route_results", []))
            route_notice = state["route_notice"]
            map_attempts = list(state["map_attempts"])
            policy = ToolPolicy.model_validate(state["tool_policy"]) if state.get("tool_policy") else None
            for call in calls:
                name = str(call.get("name", "unknown"))
                # Continue independent route legs, but defer unrelated queries and any
                # further calls after a leg needs user confirmation or argument repair.
                if route_finished and (name not in ROUTE_TOOLS or needs_planning):
                    value = {"status": "skipped", "message": "路线查询已返回，请先核对现有结果并处理待确认信息，再决定其他查询。"}
                    publish(ToolLog(name, call.get("args")).event("skipped", result=value))
                    results.append(ToolMessage(tool_call_id=call["id"], content=json.dumps(value, ensure_ascii=False)))
                    continue
                if policy and name in ROUTE_TOOLS:
                    preferred = policy.route_tool(tool_map, state["messages"])
                    if preferred is None:
                        value = {"status": "unavailable", "message": "指定的路线工具未启用或尚未配置，无法按该方式规划。"}
                        publish(ToolLog(name, call.get("args")).event("skipped", result=value))
                        results.append(ToolMessage(tool_call_id=call["id"], content=json.dumps(value, ensure_ascii=False)))
                        route_requested, route_notice, route_finished = True, value["message"], True
                        route_result = None
                        continue
                    name = preferred
                selected = tool_map.get(name)
                if selected is None:
                    message = "无法执行该查询，请换一种描述。"
                    publish(ToolLog(name, call.get("args")).event("error", result={"status": "unavailable", "message": message}, error_code="INVALID_TOOL_CALL"))
                    raise ChatError("INVALID_TOOL_CALL", message)
                args = call["args"]
                if name in ROUTE_TOOLS:
                    args = apply_address_hints(args, state.get("confirmed_inputs", []), named_route(state["messages"]))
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
                    policy_token = executing_policy.set(policy.for_execution(state["messages"]) if policy else None)
                    location_token = executing_location.set(state.get("location"))
                    try:
                        value = await selected.ainvoke(args)
                    finally:
                        executing_location.reset(location_token)
                        executing_policy.reset(policy_token)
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
                    leg_key = route_leg_key(args)
                    position = next((index for index, item in enumerate(route_results) if item["key"] == leg_key), None)
                    if route_result is not None:
                        entry = {"key": leg_key, "route": route_result}
                        if position is None:
                            route_results.append(entry)
                        else:
                            route_results[position] = entry
                    elif position is not None:
                        route_results.pop(position)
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
            return {"messages": results, "tool_calls": count, "route_requested": route_requested, "route_result": route_result, "map_attempts": map_attempts,
                    "route_results": route_results,
                    "route_notice": route_notice,
                    "next_step": "plan" if needs_planning else "integrate" if route_finished else "plan"}

        async def draft_answer(state: State):
            if state["route_requested"] and not state.get("route_results"):
                return {"reviewed_reply": state["route_notice"] or safe_route_reply(None), "next_step": "answer"}
            result, update = await invoke_agent("answer", state)
            if any(call["name"] != "request_human_input" for call in result.tool_calls):
                raise ChatError("INVALID_TOOL_CALL", "回复阶段只能请求用户确认，请重新发送需求。")
            if result.tool_calls:
                return {**update, "messages": [result], "next_step": "gate"}
            draft = result.content if isinstance(result.content, str) else ""
            return {**update, "draft_reply": draft, "next_step": "review_answer"}

        async def review_answer(state: State):
            # Draft/review node model chunks stay private; only the final answer node can publish text.
            if state["route_requested"]:
                routes = [item["route"] for item in state.get("route_results", [])]
                if len(routes) > 1:
                    approved = bool(state["draft_reply"]) and await reply_reviewer.review_routes(
                        state["draft_reply"], routes, state["messages"], [])
                else:
                    approved = bool(state["draft_reply"]) and await reply_reviewer.review(
                        state["draft_reply"], routes[0] if routes else None, state["messages"], [])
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
                return {"review_attempts": attempts, "next_step": "draft_answer",
                        "stage_feedback": {**state["stage_feedback"], "answer": [SystemMessage(content=
                            "上一版回复未通过可行性检查。仅使用已核验路线，核对用户要求、线路、上下车站，说明这是查询时刻估算，不保证实时可乘或未来班次。") ]}}
            return {"review_attempts": attempts, "route_result": None, "route_results": [],
                    "reviewed_reply": "暂时无法确认查询到的方案符合你的出行条件，不能作为可行路线推荐。请补充或调整出发时间、起终点或出行要求后重试。",
                    "next_step": "answer"}

        async def answer(state: State):
            if state["route_requested"]:
                for item in state.get("route_results", []):
                    route = public_route(item["route"])
                    if route is not None:
                        get_stream_writer()(BusinessEvent("route", route))
            return {"messages": [AIMessage(content=state["reviewed_reply"])]}

        # 只有最终回答节点的文本对外流出；规划和工具内部消息不会直接暴露给页面。
        builder = StateGraph(State)
        builder.add_node("analyze", analyze)
        builder.add_node("plan", plan)
        builder.add_node("integrate", integrate)
        builder.add_node("gate", gate)
        builder.add_node("human_input", human_input)
        builder.add_node("tools", execute_tools)
        builder.add_node("answer", answer)
        builder.add_node("draft_answer", draft_answer)
        builder.add_node("review_answer", review_answer)
        builder.add_conditional_edges("draft_answer", lambda state: state["next_step"],
                                      {"gate": "gate", "answer": "answer", "review_answer": "review_answer"})
        builder.add_conditional_edges("review_answer", lambda state: state["next_step"],
                                      {"answer": "answer", "draft_answer": "draft_answer"})
        builder.add_edge(START, "analyze")
        builder.add_conditional_edges("analyze", lambda state: state["next_step"],
                                      {"gate": "gate", "analyze": "analyze", "plan": "plan"})
        builder.add_conditional_edges("plan", lambda state: state["next_step"],
                                      {"gate": "gate", "integrate": "integrate"})
        builder.add_conditional_edges("integrate", lambda state: state["next_step"],
                                      {"gate": "gate", "integrate": "integrate", "plan": "plan", "draft_answer": "draft_answer"})
        builder.add_conditional_edges("gate", lambda state: state["next_step"],
                                      {**{name: name for name in ("tools", "human_input", "analyze", "plan", "integrate")},
                                       "answer": "draft_answer"})
        builder.add_conditional_edges("tools", lambda state: state["next_step"],
                                      {"plan": "plan", "integrate": "integrate"})
        builder.add_edge("human_input", "analyze")
        builder.add_edge("answer", END)
        self.checkpointer = InMemorySaver()
        self.graph = builder.compile(checkpointer=self.checkpointer)
        self.settings = settings
        self.pending = PendingInputs(settings.max_pending_inputs, settings.human_input_ttl_seconds,
                                     self.checkpointer.delete_thread)

    async def stream(self, request: ChatRequest):
        self.pending.prune()
        values = None
        custom_values = {}
        if request.resume_token and request.human_input is not None:
            # 先查看并校验，再消费一次性凭据；表单错误可修正后用同一凭据重交。
            thread_id = self.pending.peek(request.resume_token)
            snapshot = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
            if request.human_input.action == "submit":
                custom_values = validate_custom_values(snapshot.values["pending_input"], request.human_input.values, request.human_input.custom_values)
                values = validate_submission(snapshot.values["pending_input"], request.human_input.values, custom_values)
            elif request.human_input.values or request.human_input.custom_values:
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
            policy = request.tool_policy.model_dump() if request.tool_policy else None
            location_update = {"location": request.location.model_dump()} if request.location else {}
            input_value = Command(update={"tool_policy": policy, **location_update}, resume={"values": values, "custom_values": custom_values} if values is not None else request.message) if request.resume_token else {
                "location": request.location.model_dump() if request.location else None,
                "confirmed_inputs": [],
                "tool_policy": policy,
                "messages": messages, "tool_calls": 0, "next_step": "analyze",
                "pending_input": None, "unanswered_calls": [],
                "analysis": {}, "integration": {}, "active_agent": "analyze", "stage_steps": {}, "stage_feedback": {},
                "route_requested": False, "route_result": None, "route_results": [], "map_attempts": [],
                "route_notice": "",
                "draft_reply": "", "reviewed_reply": "", "review_attempts": 0,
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
                        async for delta in text_deltas(content):
                            yield delta
                    elif isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                                async for delta in text_deltas(block["text"]):
                                    yield delta
        finally:
            # 只有真正暂停的线程保留检查点；完成、取消、异常和断线都清理执行状态。
            if not paused:
                await self.checkpointer.adelete_thread(thread_id)
