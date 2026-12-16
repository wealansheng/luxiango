"""Counts execution boundaries, not model intentions or hidden provider substeps."""
import asyncio
import time
from contextlib import AsyncExitStack
from uuid import uuid4
import unittest

import httpx
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from luxiango_agents.errors import ChatError
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.providers.tencent import TencentMapProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.usage import RequestUsage, TokenUsageCallback, current_usage
from test_human import ask_call, route_call, text_field
import test_map_fallback_review as fallback_tests
ROUTE_ARGS = fallback_tests.ROUTE_ARGS
from test_tencent import MapFixture
from test_usage import expected_report


class CallCounterTests(unittest.IsolatedAsyncioTestCase):
    async def test_failing_and_cancelled_actual_tools_are_each_counted_once(self):
        entered = asyncio.Event()
        @tool
        async def failing_external() -> str:
            """Protocol substitute for an unavailable external dependency."""
            raise ChatError("TRANSIT_UNAVAILABLE", "temporarily unavailable")
        @tool
        async def cancelled_external() -> str:
            """Protocol substitute for a pending dependency cancelled by the caller."""
            entered.set(); await asyncio.Event().wait()
            return "unreachable"
        usage = RequestUsage(); context = current_usage.set(usage)
        try:
            config = {"callbacks": [TokenUsageCallback()]}
            with self.assertRaises(ChatError): await failing_external.ainvoke({}, config=config)
            task = asyncio.create_task(cancelled_external.ainvoke({}, config=config))
            await entered.wait(); task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
            self.assertEqual(usage.snapshot(), expected_report(tools={"failing_external": 1, "cancelled_external": 1}))
        finally:
            current_usage.reset(context)

    async def test_model_and_tool_starts_are_counted_once_per_run_even_on_failure(self):
        usage, handler = RequestUsage(), TokenUsageCallback()
        context = current_usage.set(usage)
        try:
            model_run, tool_run = uuid4(), uuid4()
            await handler.on_chat_model_start({}, [], run_id=model_run)
            await handler.on_llm_start({}, [], run_id=model_run)
            await handler.on_tool_start({"name": "search_transit"}, "{}", run_id=tool_run)
            await handler.on_tool_start({"name": "search_transit"}, "{}", run_id=tool_run)
            await handler.on_llm_error(RuntimeError("model failed"), run_id=model_run)
            await handler.on_tool_error(RuntimeError("provider failed"), run_id=tool_run)
            self.assertEqual(usage.snapshot(), expected_report(models=1, tools={"search_transit": 1}))
            self.assertEqual(usage.missing_token_runs, {str(model_run)})
        finally:
            current_usage.reset(context)

    async def test_parallel_request_contexts_keep_model_and_tool_names_isolated(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def run(name, count):
            usage = RequestUsage(); context = current_usage.set(usage)
            try:
                handler = TokenUsageCallback()
                for _ in range(count):
                    await handler.on_chat_model_start({}, [], run_id=uuid4())
                    await handler.on_tool_start({"name": name}, "{}", run_id=uuid4())
                entered.set(); await release.wait()
                return usage.snapshot()
            finally:
                current_usage.reset(context)
        tasks = [asyncio.create_task(run("list_cities", 1)), asyncio.create_task(run("search_transit", 2))]
        await entered.wait(); release.set()
        self.assertEqual(await asyncio.gather(*tasks), [expected_report(models=1, tools={"list_cities": 1}), expected_report(models=2, tools={"search_transit": 2})])
        self.assertIsNone(current_usage.get())


class TencentCountHealthTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_is_a_local_snapshot_and_three_requests_have_separate_endpoint_counts(self):
        fixture, usage = MapFixture(), RequestUsage()
        context = current_usage.set(usage)
        try:
            async with fixture.client() as client:
                provider = TencentMapProvider(client, "fixture-only")
                self.assertEqual(provider.health()["status"], "not_checked")
                self.assertEqual(fixture.calls, [])
                await provider.plan_route(**ROUTE_ARGS)
                health = provider.health()
                self.assertEqual(health["status"], "ok")
                self.assertTrue(health["checked_at"])
                self.assertEqual(set(health["endpoints"]), {"place_search", "transit"})
                for endpoint in health["endpoints"].values():
                    self.assertEqual(endpoint["status"], "ok")
                    self.assertEqual(endpoint["provider_code"], 0)
                    self.assertEqual(endpoint["http_status"], 200)
                self.assertEqual(len(fixture.calls), 3)
                provider.health(); self.assertEqual(len(fixture.calls), 3)
                self.assertNotIn("fixture-only", str(health))
            self.assertEqual(usage.snapshot(), expected_report(tencent={"place_search": 2, "transit": 1}))
        finally:
            current_usage.reset(context)

    async def test_stale_endpoint_observation_is_cleared_after_fifteen_minutes(self):
        fixture, usage = MapFixture(), RequestUsage()
        context = current_usage.set(usage)
        try:
            async with fixture.client() as client:
                provider = TencentMapProvider(client, "fixture-only")
                await provider.resolve("上海", "人民广场", "", "origin")
                provider._observations["place_search"] = (time.monotonic() - 901, provider._observations["place_search"][1])
                health = provider.health()
                self.assertEqual(health["endpoints"]["place_search"], {"status": "not_checked"})
                self.assertEqual(health["status"], "not_checked")
                self.assertNotIn("checked_at", health)
        finally:
            current_usage.reset(context)

    async def test_quota_failure_counts_attempt_and_updates_sanitized_health(self):
        fixture, usage = MapFixture(), RequestUsage(); fixture.error = True; fixture.error_code = 121
        context = current_usage.set(usage)
        try:
            async with fixture.client() as client:
                provider = TencentMapProvider(client, "fixture-only")
                with self.assertRaises(ChatError) as error:
                    await provider.resolve("上海", "人民广场", "", "origin")
                self.assertEqual(error.exception.code, "MAP_QUOTA_EXCEEDED")
                health = provider.health()
                self.assertEqual(health["status"], "quota_exceeded")
                self.assertEqual(health["endpoints"]["place_search"]["provider_code"], 121)
                self.assertNotIn("secret key diagnostics", str(health))
                self.assertNotIn("fixture-only", str(health))
                self.assertEqual(len(fixture.calls), 1)
            self.assertEqual(usage.snapshot(), expected_report(tencent={"place_search": 1}))
        finally:
            current_usage.reset(context)

    async def test_validation_rejects_before_http_and_cancelled_http_still_counts(self):
        usage = RequestUsage(); context = current_usage.set(usage)
        entered, release = asyncio.Event(), asyncio.Event()
        async def handler(request):
            entered.set(); await release.wait()
            return httpx.Response(200, json={"status": 0, "data": []})
        try:
            async with httpx.AsyncClient(base_url="https://maps.fixture.invalid", transport=httpx.MockTransport(handler)) as client:
                provider = TencentMapProvider(client, "fixture-only")
                with self.assertRaises(ChatError):
                    await provider.plan_route("上海", "起点", "终点", preference="invented")
                self.assertEqual(usage.snapshot(), expected_report())
                task = asyncio.create_task(provider.resolve("上海", "人民广场", "", "origin"))
                await entered.wait(); task.cancel()
                with self.assertRaises(asyncio.CancelledError): await task
                self.assertEqual(usage.snapshot(), expected_report(tencent={"place_search": 1}))
                self.assertNotIn("fixture-only", str(provider.health()))
        finally:
            current_usage.reset(context)

    async def test_http_failure_counts_one_attempt_and_health_reports_transport_status(self):
        usage = RequestUsage(); context = current_usage.set(usage)
        try:
            async with httpx.AsyncClient(base_url="https://maps.fixture.invalid", transport=httpx.MockTransport(lambda _: httpx.Response(503, text="private upstream response"))) as client:
                provider = TencentMapProvider(client, "fixture-only")
                with self.assertRaises(ChatError): await provider.resolve("上海", "人民广场", "", "origin")
                health = provider.health()
                self.assertEqual(health["status"], "unavailable")
                self.assertEqual(health["endpoints"]["place_search"]["http_status"], 503)
                self.assertNotIn("private upstream response", str(health))
            self.assertEqual(usage.snapshot(), expected_report(tencent={"place_search": 1}))
        finally:
            current_usage.reset(context)


class HitlAndToolCountTests(unittest.IsolatedAsyncioTestCase):
    async def test_pause_counts_confirmation_once_and_resume_only_counts_new_executed_tool(self):
        helper = fallback_tests.MapFallbackReviewTests()
        async with AsyncExitStack() as stack:
            graph, _, _ = await helper.graph(stack, [ask_call("ask-origin", [text_field("origin_address")]),
                route_call("confirmed-route", **ROUTE_ARGS), AIMessage(content="乘坐地铁2号线。")])
            usage = RequestUsage(); context = current_usage.set(usage)
            try:
                output = [item async for item in graph.stream(ChatRequest(messages=[], message="规划路线"))]
            finally: current_usage.reset(context)
            paused = next(item for item in output if isinstance(item, InputRequired))
            self.assertEqual(usage.snapshot(), expected_report(models=1, tools={"request_human_input": 1}))
            resumed = RequestUsage(); context = current_usage.set(resumed)
            try:
                await helper.collect(graph, resume_token=paused.resume_token, human_input={"action": "submit", "values": {"origin_address": "人民大道185号"}})
            finally: current_usage.reset(context)
            report = resumed.snapshot()
            self.assertEqual(report["tool_counts"], {"plan_transit_route": 1})
            self.assertEqual(report["tool_calls"], 1)
            self.assertEqual(report["tencent_api_counts"], {"place_search": 2, "transit": 1})
            self.assertEqual(report["tencent_api_calls"], 3)


if __name__ == "__main__": unittest.main()
