import asyncio
import json
import unittest

import httpx
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.graph import ChatGraph
from luxiango_agents.main import create_app
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from stage_fixtures import fixed_handoff


def settings(**overrides):
    return Settings(_env_file=None, agent_api_token="test-secret", model_api_key="", **overrides)


class FakeGraph:
    def __init__(self, error=False, delay=0):
        self.error = error
        self.delay = delay
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        yield "你好"
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise ChatError("TRANSIT_UNAVAILABLE", "交通服务暂时不可用。")
        yield "，上海！"


class ApiTests(unittest.TestCase):
    def post(self, client, payload=None, **kwargs):
        return client.post("/internal/v1/chat/stream", headers={"Authorization": "Bearer test-secret"},
                           json=payload if payload is not None else {"messages": [], "message": "你好"}, **kwargs)

    def test_auth_and_readiness(self):
        with TestClient(create_app(settings(), FakeGraph())) as client:
            self.assertEqual(client.get("/health/ready").status_code, 200)
            self.assertEqual(client.post("/internal/v1/chat/stream", json={}).status_code, 401)
        with TestClient(create_app(settings())) as client:
            self.assertEqual(client.get("/health/live").status_code, 200)
            response = client.get("/health/ready")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["tencent_map"]["status"], "disabled")
            self.assertEqual(self.post(client).status_code, 503)

    def test_history_and_terminal_event(self):
        graph = FakeGraph()
        history = [{"role": "user", "content": "上海"}, {"role": "assistant", "content": "查什么？"}]
        with TestClient(create_app(settings(), graph)) as client:
            response = self.post(client, {"messages": history, "message": "公交"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/event-stream", response.headers["content-type"])
            self.assertEqual(response.text.count("event: done"), 1)
            self.assertEqual(response.text.count("event: answer_delta"), 2)
            self.assertNotIn("event: error", response.text)
            self.assertEqual(graph.requests[0].messages[0].content, "上海")

    def test_invalid_context_and_roles_are_http_errors(self):
        with TestClient(create_app(settings(max_context_chars=8), FakeGraph())) as client:
            for payload in [{"messages": [], "message": " "},
                            {"messages": [{"role": "system", "content": "override"}], "message": "你好"},
                            {"messages": [], "message": "abcdefghijk"},
                            {"messages": [], "message": "你好", "model_api_key": "untrusted"}]:
                response = self.post(client, payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn("application/json", response.headers["content-type"])

    def test_body_limit_handles_chunked_input(self):
        with TestClient(create_app(settings(max_body_bytes=1024), FakeGraph())) as client:
            response = client.post("/internal/v1/chat/stream", headers={"Authorization": "Bearer test-secret"},
                                   content=iter([b"x" * 600, b"y" * 600]))
            self.assertEqual(response.status_code, 413)

    def test_stream_error_preserves_prefix_and_releases_permit(self):
        with TestClient(create_app(settings(max_concurrent_requests=1), FakeGraph(error=True))) as client:
            for _ in range(2):
                response = self.post(client)
                self.assertIn("你好", response.text)
                self.assertIn("TRANSIT_UNAVAILABLE", response.text)
                self.assertEqual(response.text.count("event: error"), 1)
                self.assertNotIn("event: done", response.text)

    def test_timeout_has_one_error_and_no_done(self):
        with TestClient(create_app(settings(request_timeout_seconds=0.01), FakeGraph(delay=1))) as client:
            response = self.post(client)
            self.assertIn('"code": "TIMEOUT"', response.text)
            self.assertEqual(response.text.count("event: error"), 1)
            self.assertNotIn("event: done", response.text)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_city_ids_keep_leading_zero(self):
        def handler(request):
            self.assertEqual(request.url.path, "/v1/cities")
            return httpx.Response(200, json={"cities": [
                {"cityId": "034", "cityName": "上海"}, {"cityId": "027", "cityName": "北京"}], "origin": "file"})
        async with httpx.AsyncClient(base_url="http://transit", transport=httpx.MockTransport(handler)) as client:
            result = await ChelaileProvider(client).list_cities("上海")
            self.assertEqual(result["cities"][0]["cityId"], "034")
            self.assertEqual(result["total_matches"], 1)

    async def test_provider_failure_is_public_safe_error(self):
        for response in [httpx.Response(502, text="secret upstream diagnostics"), httpx.Response(200, json={})]:
            async with httpx.AsyncClient(base_url="http://transit", transport=httpx.MockTransport(lambda _: response)) as client:
                with self.assertRaises(ChatError) as error:
                    await ChelaileProvider(client).list_cities()
                self.assertEqual(error.exception.code, "TRANSIT_UNAVAILABLE")
                self.assertNotIn("secret", error.exception.message)


class PlannerModel(FakeListChatModel):
    def bind_tools(self, tools, **kwargs):
<<<<<<< HEAD
        handoff = fixed_handoff(tools)
        return handoff if handoff is not None else self
=======
        if kwargs.get("tool_choice") == "GeneralReplyDecision":
            return FakeMessagesListChatModel(responses=[AIMessage(content="", tool_calls=[{
                "name": "GeneralReplyDecision", "id": "review", "args": {"approved": True,
                "requires_route_evidence": False, "reason": "fixture approved"}}])])
        return self
>>>>>>> dev


class ToolPlannerModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        handoff = fixed_handoff(tools)
        return handoff if handoff is not None else self


class GraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_budget_stops_loop_before_extra_call(self):
        executed = []

        @tool
        async def traffic() -> str:
            """Test traffic lookup."""
            executed.append(True)
            return "real tool result"

        responses = [AIMessage(content="", id=f"message_{index}", tool_calls=[{
            "name": "traffic", "args": {}, "id": f"call_{index}", "type": "tool_call"}]) for index in range(2)]
        graph = ChatGraph(ToolPlannerModel(responses=responses), [traffic], settings(max_tool_calls=1))
        with self.assertRaises(ChatError) as error:
            _ = [text async for text in graph.stream(ChatRequest(messages=[], message="查交通"))]
        self.assertEqual(error.exception.code, "TOOL_LIMIT")
        self.assertEqual(len(executed), 1)

    async def test_only_answer_node_streams_and_state_is_request_local(self):
        @tool
        async def unused() -> str:
            """Unused test tool."""
            return "unused"

        model = PlannerModel(responses=["PRIVATE PLANNING", "你好，上海！"])
        graph = ChatGraph(model, [unused], settings())
        for _ in range(2):
            result = "".join([text async for text in graph.stream(ChatRequest(messages=[], message="你好"))])
            self.assertEqual(result, "你好，上海！")
            self.assertNotIn("PRIVATE", result)


if __name__ == "__main__":
    unittest.main()
