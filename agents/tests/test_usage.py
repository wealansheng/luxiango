import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai import ChatOpenAI

from luxiango_agents.config import Settings
from luxiango_agents.graph import ChatGraph
from luxiango_agents.main import create_app
from luxiango_agents.models import create_model
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.tools import create_tools
from luxiango_agents.usage import (RequestUsage, TokenUsageCallback, UsageMiddleware, current_usage,
                                   model_tokens, record_search)
from test_human import ask_call
from test_routing import PlanningModel, RoutingFixture
from test_web_search import SearchFixture, search_call
from stage_fixtures import completion


def with_usage(message, total):
    return message.model_copy(update={"usage_metadata": {"input_tokens": total - 1, "output_tokens": 1, "total_tokens": total}})


class UsageCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_usage_fallbacks_deduplication_and_error_metadata(self):
        handler = TokenUsageCallback()
        usage = RequestUsage()
        context = current_usage.set(usage)
        try:
            response = LLMResult(generations=[[ChatGeneration(message=with_usage(AIMessage(content="完成"), 10))]],
                                 llm_output={"token_usage": {"prompt_tokens": 20, "completion_tokens": 3, "total_tokens": 23}})
            run = uuid4()
            await handler.on_llm_end(response, run_id=run)
            await handler.on_llm_end(response, run_id=run)
            self.assertEqual(usage.total_token, 23)  # Prefer the provider total; do not sum both metadata copies.
            partial = LLMResult(generations=[[ChatGeneration(message=with_usage(AIMessage(content="部分"), 7))]])
            await handler.on_llm_error(RuntimeError("fixture failure"), run_id=uuid4(), response=partial)
            self.assertEqual(usage.total_token, 30)
            self.assertEqual(model_tokens(LLMResult(generations=[], llm_output={"usage": {"input_tokens": 2, "output_tokens": 3}})), 5)
            self.assertIsNone(model_tokens(LLMResult(generations=[])))
            self.assertIsNone(model_tokens(LLMResult(generations=[], llm_output={"usage": {"total_tokens": -1}})))
        finally:
            current_usage.reset(context)

    async def test_parallel_requests_are_isolated_and_report_after_stream_completion(self):
        entered = asyncio.Event()
        finish = asyncio.Event()

        async def app(scope, receive, send):
            usage = current_usage.get()
            usage.add_tokens(uuid4(), scope["tokens"])
            for _ in range(scope["searches"]): record_search()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            entered.set()
            await finish.wait()
            await send({"type": "http.response.body", "body": b"done"})

        async def receive(): return {"type": "http.request", "body": b""}
        async def send(message): pass
        middleware = UsageMiddleware(app)
        output = StringIO()
        with redirect_stdout(output):
            tasks = [asyncio.create_task(middleware({"type": "http", "method": "POST", "path": "/internal/v1/chat/stream",
                     "tokens": tokens, "searches": searches}, receive, send)) for tokens, searches in [(11, 1), (29, 2)]]
            await entered.wait()
            self.assertEqual(output.getvalue(), "")
            finish.set()
            await asyncio.gather(*tasks)
        reports = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(sorted(reports, key=lambda report: report["total_token"]),
                         [{"total_token": 11, "search_count": 1}, {"total_token": 29, "search_count": 2}])
        self.assertIsNone(current_usage.get())

    async def test_cancellation_and_exception_each_report_once_and_clear_context(self):
        for cancel in [False, True]:
            entered = asyncio.Event()
            async def app(scope, receive, send):
                current_usage.get().add_tokens(uuid4(), 9)
                record_search()
                entered.set()
                if cancel: await asyncio.sleep(10)
                raise RuntimeError("fixture failure")
            async def noop(*args): pass
            output = StringIO()
            with redirect_stdout(output):
                task = asyncio.create_task(UsageMiddleware(app)({"type": "http", "method": "POST", "path": "/internal/v1/chat/stream"}, noop, noop))
                await entered.wait()
                if cancel: task.cancel()
                with self.assertRaises(asyncio.CancelledError if cancel else RuntimeError): await task
            self.assertEqual(output.getvalue().splitlines(), ['{"total_token": 9, "search_count": 1}'])
            self.assertIsNone(current_usage.get())


class UsageApiTests(unittest.TestCase):
    def request(self, model, web=None, *, enabled=True):
        traffic = RoutingFixture()
        provider_client = traffic.client()
        settings = Settings(_env_file=None, agent_api_token="fixture-only", web_search_enabled=enabled,
                            bocha_api_key="fixture-only" if enabled else "")
        graph = ChatGraph(model, create_tools(ChelaileProvider(provider_client)), settings, web)
        output = StringIO()
        try:
            with redirect_stdout(output):
                with TestClient(create_app(settings, graph)) as client:
                    self.assertEqual(client.get("/health/live").status_code, 200)
                    self.assertEqual(output.getvalue(), "")
                    response = client.post("/internal/v1/chat/stream", headers={"Authorization": "Bearer fixture-only"},
                                           json={"messages": [], "message": "上海出游"})
            lines = output.getvalue().splitlines()
            self.assertEqual(len(lines), 1)
            return response, json.loads(lines[0])
        finally:
            asyncio.run(provider_client.aclose())

    def test_planning_and_answer_tokens_plus_actual_search_are_combined(self):
        model = PlanningModel(responses=[with_usage(search_call(city="上海"), 7), with_usage(AIMessage(content="参考建议 [1]"), 11)])
        response, report = self.request(model, SearchFixture())
        self.assertIn("event: done", response.text)
        self.assertEqual(report, {"total_token": 18, "search_count": 1})
        self.assertNotIn("total_token", response.text)

    def test_answer_stage_clarification_emits_a_card_and_counts_both_model_calls(self):
        decision = with_usage(ask_call("answer_confirmation"), 9)
        decision.content = "不应作为正文发送的草稿"
        response, report = self.request(PlanningModel(responses=[with_usage(AIMessage(content="准备回答"), 5), decision]), enabled=False)
        self.assertEqual(report, {"total_token": 14, "search_count": 0})
        self.assertIn("event: input_required", response.text)
        self.assertEqual(response.text.count("event: answer_delta"), 1)
        self.assertEqual(response.text.count("event: done"), 1)
        self.assertNotIn("草稿", response.text)
        self.assertNotIn("event: error", response.text)

    def test_search_rewrite_and_failed_attempt_are_counted_without_inventing_tokens(self):
        for web, expected in [(SearchFixture(pages=[]), 2), (SearchFixture(error=True), 1)]:
            response, report = self.request(PlanningModel(responses=[with_usage(search_call(city="上海"), 8),
                with_usage(ask_call("clarify"), 3)]), web)
            self.assertEqual(report, {"total_token": 8 if web.error else 11, "search_count": expected})
            self.assertIn("event: error" if web.error else "event: done", response.text)
            if not web.error:
                self.assertIn("event: input_required", response.text)

    def test_human_pause_and_disabled_search_do_not_count_as_search_requests(self):
        for message, enabled in [(ask_call("confirm"), True), (search_call(city="上海"), False)]:
            response, report = self.request(PlanningModel(responses=[with_usage(message, 6)]), SearchFixture(), enabled=enabled)
            self.assertEqual(report, {"total_token": 6, "search_count": 0})
            self.assertIn("event: done", response.text)

    def test_real_openai_protocol_usage_chunk_is_requested_and_aggregated_without_a_server(self):
        requests = []
        def handler(request):
            payload = json.loads(request.content)
            requests.append(payload)
            self.assertEqual(payload.get("stream_options"), {"include_usage": True})
            names = {item["function"]["name"] for item in payload.get("tools", [])}
            completed = next((name for name in ("submit_analysis", "submit_integration") if name in names), None)
            if completed:
                self.assertEqual(names, {completed, "request_human_input"})
                total = 11 if completed == "submit_analysis" else 19
                call = completion(completed).tool_calls[0]
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": call["id"], "type": "function",
                    "function": {"name": completed, "arguments": json.dumps(call["args"])}}]}
            else:
                planning = "plan_transit_route" in names
                total = 17 if planning else 23
                delta = {"role": "assistant", "content": "内部规划" if planning else "你好"}
                if not planning:
                    self.assertEqual(names, {"request_human_input"})
            chunk = {"id": f"fixture-{total}", "model": "fixture-model", "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
            final = {"id": f"fixture-{total}", "model": "fixture-model", "choices": [], "usage": {
                "prompt_tokens": total - 1, "completion_tokens": 1, "total_tokens": total}}
            body = "data: " + json.dumps(chunk, ensure_ascii=False) + "\n\ndata: " + json.dumps(final) + "\n\ndata: [DONE]\n\n"
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=body.encode())
        async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            model = ChatOpenAI(model="fixture-model", api_key="fixture-only", base_url="https://fixture.invalid/v1",
                               streaming=True, stream_usage=True, http_async_client=async_client)
            response, report = self.request(model, enabled=False)
            self.assertIn("你好", response.text)
            self.assertNotIn("内部规划", response.text)
            self.assertEqual(len(requests), 4)
            self.assertEqual(report, {"total_token": 70, "search_count": 0})
        finally:
            asyncio.run(async_client.aclose())

    def test_model_factory_requests_stream_usage(self):
        model = create_model(Settings(_env_file=None, model_api_key="fixture-only"))
        self.assertTrue(model.stream_usage)
