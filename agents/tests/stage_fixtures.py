"""既有业务测试固定分析/整合交接，四角色行为另由 test_stages 独立验证。"""
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda


def completion(name, **values):
    defaults = ({"goal": "处理当前用户需求", "tasks": ["处理当前问题"], "confirmed_context": [], "query_kind": "chat"}
                if name == "submit_analysis" else {"facts": [], "answer_outline": ["依据工具结果回答"],
                    "limitations": [], "next_action": "answer", "reason": ""})
    return AIMessage(content="", tool_calls=[{"name": name, "args": {**defaults, **values},
        "id": uuid4().hex, "type": "tool_call"}])


def fixed_handoff(tools):
    names = {item["name"] if isinstance(item, dict) else item.name for item in tools}
    for name in ("submit_analysis", "submit_integration"):
        if name in names:
            return RunnableLambda(lambda _, selected=name: completion(selected))
    return None
