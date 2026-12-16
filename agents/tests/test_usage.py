import asyncio
import json
from contextlib import redirect_stdout
from io import StringIO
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
                                   model_tokens)
from test_human import ask_call
from test_routing import PlanningModel, RoutingFixture
<<<<<<< HEAD
from test_web_search import SearchFixture, search_call
from stage_fixtures import completion
=======
>>>>>>> dev


def with_usage(message, total):
    return message.model_copy(update={"usage_metadata": {"input_tokens": total - 1, "output_tokens": 1, "total_tokens": total}})


def expected_report(total=0, *, models=0, tools=None, tencent=None):
    tools, tencent = tools or {}, tencent or {}
    return {"total_token": total, "model_calls": models, "tool_calls": sum(tools.values()),
            "tool_counts": tools, "tencent_api_calls": sum(tencent.values()), "tencent_api_counts": tencent}


def snapshot(report):
    return {key: report[key] for key in expected_report()}


class Reporter:
    def __init__(self):
        self.reports = []

    async def report(self, request_id, report):
        self.reports.append((request_id, report))

    async def close(self):
        pass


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
        reporter = Reporter()

        async def app(scope, receive, send):
            usage = current_usage.get()
            usage.add_tokens(uuid4(), scope["tokens"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            entered.set()
            await finish.wait()
            await send({"type": "http.response.body", "body": b"event: done\n"})

        async def receive(): return {"type": "http.request", "body": b""}
        async def send(message): pass
        middleware = UsageMiddleware(app, reporter)
        def scope(tokens):
            return {"type": "http", "method": "POST", "path": "/internal/v1/chat/stream", "tokens": tokens,
                    "luxiango_usage_authorized": True, "headers": [(b"x-request-id", str(uuid4()).encode())]}
        output = StringIO()
        with redirect_stdout(output):
            tasks = [asyncio.create_task(middleware(scope(tokens), receive, send)) for tokens in [11, 29]]
            await entered.wait()
            self.assertEqual(output.getvalue(), "")
            finish.set()
            await asyncio.gather(*tasks)
        self.assertEqual(output.getvalue(), "")  # 用量只回传后端，不在控制台输出。
        self.assertEqual(len(reporter.reports), 2)
        self.assertEqual(sorted((snapshot(report) for _, report in reporter.reports), key=lambda item: item["total_token"]),
                         [expected_report(11), expected_report(29)])
        self.assertIsNone(current_usage.get())

    async def test_cancellation_and_exception_each_report_once_and_clear_context(self):
        for cancel in [False, True]:
            entered = asyncio.Event()
            reporter = Reporter()
            async def app(scope, receive, send):
                current_usage.get().add_tokens(uuid4(), 9)
                entered.set()
                if cancel: await asyncio.sleep(10)
                raise RuntimeError("fixture failure")
            async def noop(*args): pass
            scope = {"type": "http", "method": "POST", "path": "/internal/v1/chat/stream",
                     "luxiango_usage_authorized": True, "headers": [(b"x-request-id", str(uuid4()).encode())]}
            output = StringIO()
            with redirect_stdout(output):
                task = asyncio.create_task(UsageMiddleware(app, reporter)(scope, noop, noop))
                await entered.wait()
                if cancel: task.cancel()
                with self.assertRaises(asyncio.CancelledError if cancel else RuntimeError): await task
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(len(reporter.reports), 1)
            self.assertEqual(snapshot(reporter.reports[0][1]), expected_report(9))
            self.assertTrue(reporter.reports[0][1]["partial"])
            self.assertIsNone(current_usage.get())


class UsageApiTests(unittest.TestCase):
    def request(self, model):
        traffic = RoutingFixture()
        provider_client = traffic.client()
        settings = Settings(_env_file=None, agent_api_token="fixture-only")
        graph = ChatGraph(model, create_tools(ChelaileProvider(provider_client)), settings)
        reporter = Reporter()
        request_id = str(uuid4())
        output = StringIO()
        try:
            with redirect_stdout(output):
                with TestClient(create_app(settings, graph, reporter)) as client:
                    self.assertEqual(client.get("/health/live").status_code, 200)
                    response = client.post("/internal/v1/chat/stream",
                                           headers={"Authorization": "Bearer fixture-only", "X-Request-ID": request_id},
                                           json={"messages": [], "message": "上海出游"})
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(len(reporter.reports), 1)
            self.assertEqual(reporter.reports[0][0], request_id)
            return response, snapshot(reporter.reports[0][1])
        finally:
            asyncio.run(provider_client.aclose())

    def test_planning_and_answer_tokens_are_combined(self):
        model = PlanningModel(responses=[with_usage(AIMessage(content="内部规划"), 7), with_usage(AIMessage(content="你好"), 11)])
        response, report = self.request(model)
        self.assertIn("event: done", response.text)
        self.assertEqual(report, expected_report(18, models=3))
        self.assertNotIn("total_token", response.text)
        self.assertNotIn("内部规划", response.text)

<<<<<<< HEAD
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
=======
    def test_human_pause_reports_only_the_model_tokens_used(self):
        response, report = self.request(PlanningModel(responses=[with_usage(ask_call("confirm"), 6)]))
        self.assertEqual(report, expected_report(6, models=1, tools={"request_human_input": 1}))
        self.assertIn("event: done", response.text)
        self.assertIn("event: tool_log", response.text)
>>>>>>> dev

    def test_real_openai_protocol_usage_chunk_is_requested_and_aggregated_without_a_server(self):
        requests = []
        def handler(request):
            payload = json.loads(request.content)
            requests.append(payload)
            self.assertEqual(payload.get("stream_options"), {"include_usage": True})
<<<<<<< HEAD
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
=======
            total = 17 if payload.get("tools") else 23
            content = "内部规划" if payload.get("tools") else "你好"
            chunk = {"id": f"fixture-{total}", "model": "fixture-model", "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}]}
            if payload.get("tool_choice", {}).get("function", {}).get("name") == "GeneralReplyDecision":
                chunk["choices"][0]["delta"] = {"role": "assistant", "tool_calls": [{"index": 0, "id": "review", "type": "function", "function": {
                    "name": "GeneralReplyDecision", "arguments": json.dumps({"approved": True, "requires_route_evidence": False, "reason": "fixture approved"})}}]}
>>>>>>> dev
            final = {"id": f"fixture-{total}", "model": "fixture-model", "choices": [], "usage": {
                "prompt_tokens": total - 1, "completion_tokens": 1, "total_tokens": total}}
            body = "data: " + json.dumps(chunk, ensure_ascii=False) + "\n\ndata: " + json.dumps(final) + "\n\ndata: [DONE]\n\n"
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=body.encode())
        async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            model = ChatOpenAI(model="fixture-model", api_key="fixture-only", base_url="https://fixture.invalid/v1",
                               streaming=True, stream_usage=True, http_async_client=async_client)
            response, report = self.request(model)
            self.assertIn("你好", response.text)
            self.assertNotIn("内部规划", response.text)
<<<<<<< HEAD
            self.assertEqual(len(requests), 4)
            self.assertEqual(report, {"total_token": 70, "search_count": 0})
=======
            self.assertEqual(len(requests), 3)
            self.assertEqual(report, expected_report(57, models=3))
>>>>>>> dev
        finally:
            asyncio.run(async_client.aclose())

    def test_model_factory_requests_stream_usage(self):
        model = create_model(Settings(_env_file=None, model_api_key="fixture-only"))
        self.assertTrue(model.stream_usage)
