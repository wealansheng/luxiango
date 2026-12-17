"""既有业务测试固定分析/整合交接，四角色行为另由 test_stages 独立验证。"""
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.runnables import RunnableLambda


def completion(name, **values):
    defaults = ({"goal": "处理当前用户需求", "tasks": ["处理当前问题"], "confirmed_context": [], "query_kind": "chat"}
                if name == "submit_analysis" else {"facts": [], "answer_outline": ["依据工具结果回答"],
                    "limitations": [], "next_action": "answer", "reason": ""})
    return AIMessage(content="", tool_calls=[{"name": name, "args": {**defaults, **values},
        "id": uuid4().hex, "type": "tool_call"}])


def fixed_handoff(tools):
    names = {item["name"] if isinstance(item, dict) else item.__name__ if isinstance(item, type) else item.name for item in tools}
    for name in ("RouteReplyDecision", "GeneralReplyDecision"):
        if name in names:
            verdict = ({"approved": True, "requires_route_evidence": False, "reason": "fixture approved"}
                       if name == "GeneralReplyDecision" else {"approved": True, "route_matches": True,
                           "request_matches": True, "no_unsupported_claims": True, "reason": "fixture approved"})
            return FakeMessagesListChatModel(responses=[AIMessage(content="", tool_calls=[{
                "name": name, "id": "review-fixture", "args": verdict}],
                usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})])
    for name in ("submit_analysis", "submit_integration"):
        if name in names:
            return RunnableLambda(lambda _, selected=name: completion(selected))
    return None
