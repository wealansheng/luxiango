import json
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import ValidationError

from ..config import Settings
from ..errors import ChatError
from ..prompts import ANSWER_PROMPT, SYSTEM_PROMPT
from ..schemas import ChatRequest


class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls: int
    next_step: str


class ChatGraph:
    def __init__(self, model, tools: list, settings: Settings):
        planner = model.bind_tools(tools)
        tool_map = {tool.name: tool for tool in tools}

        async def plan(state: State):
            result = await planner.ainvoke(state["messages"])
            if result.tool_calls:
                return {"messages": [result], "next_step": "tools"}
            return {"next_step": "answer"}

        async def execute_tools(state: State):
            calls = state["messages"][-1].tool_calls
            count = state["tool_calls"] + len(calls)
            if count > settings.max_tool_calls:
                raise ChatError("TOOL_LIMIT", "本轮查询次数已达上限，请缩小查询范围后重试。")
            results = []
            route_finished = False
            for call in calls:
                if route_finished:
                    results.append(ToolMessage(content='{"status":"skipped","message":"规划结果已返回，请先回复用户。"}',
                                               tool_call_id=call["id"]))
                    continue
                selected = tool_map.get(call["name"])
                if selected is None:
                    raise ChatError("INVALID_TOOL_CALL", "无法执行该交通查询，请换一种描述。")
                try:
                    value = await selected.ainvoke(call["args"])
                except ValidationError as exc:
                    raise ChatError("INVALID_TOOL_CALL", "查询信息不完整，请补充城市和查询对象。") from exc
                results.append(ToolMessage(content=json.dumps(value, ensure_ascii=False), tool_call_id=call["id"]))
                route_finished = call["name"] == "plan_transit_route"
            return {"messages": results, "tool_calls": count, "next_step": "answer" if route_finished else "plan"}

        async def answer(state: State):
            result = await model.ainvoke([*state["messages"], SystemMessage(content=ANSWER_PROMPT)])
            return {"messages": [result]}

        builder = StateGraph(State)
        builder.add_node("plan", plan)
        builder.add_node("tools", execute_tools)
        builder.add_node("answer", answer)
        builder.add_edge(START, "plan")
        builder.add_conditional_edges("plan", lambda state: state["next_step"], {"tools": "tools", "answer": "answer"})
        builder.add_conditional_edges("tools", lambda state: state["next_step"], {"plan": "plan", "answer": "answer"})
        builder.add_edge("answer", END)
        self.graph = builder.compile()
        self.settings = settings

    async def stream(self, request: ChatRequest):
        messages = [SystemMessage(content=SYSTEM_PROMPT)]
        for message in request.messages:
            cls = HumanMessage if message.role == "user" else AIMessage
            messages.append(cls(content=message.content))
        messages.append(HumanMessage(content=request.message))
        async for chunk, metadata in self.graph.astream(
            {"messages": messages, "tool_calls": 0, "next_step": "plan"},
            config={"recursion_limit": self.settings.max_tool_calls * 2 + 6},
            stream_mode="messages",
        ):
            if metadata.get("langgraph_node") != "answer":
                continue
            content = chunk.content
            if isinstance(content, str) and content:
                yield content
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                        yield block["text"]
