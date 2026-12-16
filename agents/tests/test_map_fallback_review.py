"""Real graph coverage; only external HTTP providers and the review model are replaced."""
from contextlib import AsyncExitStack
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage

from luxiango_agents.config import Settings
from luxiango_agents.events import BusinessEvent
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.graph.review import RouteReplyReviewer
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.providers.tencent import TencentMapProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from luxiango_agents.usage import RequestUsage, current_usage
from test_human import ask_call, route_call, text_field
from test_routing import PlanningModel, RoutingFixture
from test_tencent import MapFixture
from test_usage import with_usage, expected_report


ROUTE_ARGS = {"city": "上海", "origin": "人民广场", "destination": "虹桥火车站"}


class ReviewUsageModel(PlanningModel):
    def bind_tools(self, tools, **kwargs):
        # Consume the explicitly supplied verdict and its usage, rather than the general fixture's autoapproval.
        return self


def route_events(output):
    return [item.data for item in output if isinstance(item, BusinessEvent) and item.name == "route"]


def text(output):
    return "".join(item for item in output if isinstance(item, str))


class MapFallbackReviewTests(unittest.IsolatedAsyncioTestCase):
    async def graph(self, stack, responses, *, traffic=None, maps=None, maps_enabled=True, reviewer=None, **settings):
        if traffic is None:
            traffic = RoutingFixture(); traffic.start = []
        maps = maps or MapFixture()
        client = await stack.enter_async_context(traffic.client())
        map_client = await stack.enter_async_context(maps.client())
        options = {"reply_reviewer": reviewer} if reviewer is not None else {}
        graph = ChatGraph(PlanningModel(responses=responses),
                          create_tools(ChelaileProvider(client), TencentMapProvider(map_client, "fixture-only") if maps_enabled else None),
                          Settings(_env_file=None, **settings), **options)
        return graph, traffic, maps

    async def collect(self, graph, **extra):
        return [item async for item in graph.stream(ChatRequest(messages=[], message="上海人民广场到虹桥火车站", **extra))]

    async def test_primary_empty_uses_real_map_contract_then_returns_verified_route(self):
        async with AsyncExitStack() as stack:
            graph, traffic, maps = await self.graph(stack, [
                route_call("route", **ROUTE_ARGS), AIMessage(content="从人民广场乘坐地铁2号线到虹桥火车站，约30分钟。")])
            output = await self.collect(graph)
        self.assertTrue(traffic.calls)
        self.assertEqual(sum(request.url.path.endswith("transit/") for request in maps.calls), 1)
        self.assertEqual(route_events(output)[0]["lines"], ["地铁2号线"])
        self.assertIn("地铁2号线", text(output))
        self.assertNotIn("fixture-only", str(output))

    async def test_primary_failure_still_attempts_map(self):
        traffic = RoutingFixture(); traffic.failure = True
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS), AIMessage(content="乘坐地铁2号线到虹桥火车站。")], traffic=traffic)
            output = await self.collect(graph)
        self.assertEqual(sum(request.url.path.endswith("transit/") for request in maps.calls), 1)
        self.assertEqual(len(route_events(output)), 1)

    async def test_map_ambiguity_requests_confirmation_before_route_is_published(self):
        maps = MapFixture(); maps.ambiguous = True
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                ask_call("confirm-map", [text_field("origin_address", "起点地址")], question="请确认人民广场的具体地址。")], maps=maps)
            output = await self.collect(graph)
        self.assertTrue(any(isinstance(item, InputRequired) for item in output))
        self.assertFalse(any(request.url.path.endswith("transit/") for request in maps.calls))
        self.assertEqual(route_events(output), [])

    async def test_map_empty_or_error_has_a_bounded_uncertain_result_without_invented_route(self):
        for scenario in ("empty", "error"):
            with self.subTest(scenario=scenario):
                maps = MapFixture(); setattr(maps, scenario, True)
                async with AsyncExitStack() as stack:
                    graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                        AIMessage(content="乘坐不存在的地铁999号线，肯定可达。")], maps=maps)
                    output = await self.collect(graph)
                self.assertLessEqual(len(maps.calls), 3)
                self.assertEqual(route_events(output), [])
                self.assertNotIn("999", text(output))
                self.assertTrue(text(output).strip())

    async def test_map_not_configured_ends_without_inventing_a_route(self):
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS)], maps_enabled=False)
            output = await self.collect(graph)
        self.assertEqual(maps.calls, [])
        self.assertEqual(route_events(output), [])
        self.assertTrue(text(output).strip())

    async def test_map_quota_exhaustion_is_sanitized_and_does_not_invent_a_route(self):
        maps = MapFixture(); maps.error = True; maps.error_code = 121
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS)], maps=maps)
            output = await self.collect(graph)
        self.assertLessEqual(len(maps.calls), 2)
        self.assertEqual(route_events(output), [])
        self.assertNotIn("secret", str(output))
        self.assertIn("额度", text(output))

    async def test_failed_map_is_not_called_again_after_initial_attempt(self):
        traffic, maps = RoutingFixture(), MapFixture()
        traffic.start = []; maps.error = True
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("initial-route", **ROUTE_ARGS),
                AIMessage(content="暂未查到可行路线。")], traffic=traffic, maps=maps)
            output = await self.collect(graph)
        self.assertEqual(len(maps.calls), 2)  # One origin/destination lookup pair, not a second attempt.
        self.assertEqual(route_events(output), [])

    async def test_not_yet_running_or_missed_last_service_is_not_published_as_feasible(self):
        for running_status in (301, 302):
            with self.subTest(running_status=running_status):
                maps = MapFixture()
                maps.route["steps"][1]["lines"][0]["running_status"] = running_status
                async with AsyncExitStack() as stack:
                    graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                        AIMessage(content="这条线路现在肯定可以乘坐。")], maps=maps)
                    output = await self.collect(graph)
                self.assertEqual(route_events(output), [])
                self.assertNotIn("现在肯定可以乘坐", text(output))
                self.assertTrue(text(output).strip())

    async def test_review_rejects_first_draft_then_only_approved_rewrite_reaches_stream(self):
        reviewer = SimpleNamespace(review=AsyncMock(side_effect=[False, True]))
        approved = "从人民广场乘坐地铁2号线至虹桥火车站，预计约30分钟。"
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                AIMessage(content="乘坐虚构的地铁999号线，保证马上到。"), AIMessage(content=approved)], reviewer=reviewer)
            output = await self.collect(graph)
        self.assertEqual(reviewer.review.await_count, 2)
        self.assertNotIn("999", text(output))
        self.assertNotIn("保证马上到", text(output))
        self.assertIn(approved, text(output))
        self.assertEqual(len(route_events(output)), 1)
        self.assertEqual(sum(request.url.path.endswith("transit/") for request in maps.calls), 1)

    async def test_two_rejected_drafts_end_without_recommending_an_unapproved_route(self):
        reviewer = SimpleNamespace(review=AsyncMock(return_value=False))
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                AIMessage(content="虚构地铁998号线。"), AIMessage(content="虚构地铁999号线。")], reviewer=reviewer)
            output = await self.collect(graph)
        self.assertEqual(reviewer.review.await_count, 2)
        self.assertNotIn("998", text(output)); self.assertNotIn("999", text(output))
        self.assertRegex(text(output), r"(?:无法|未能|不能|暂未).*(?:确认|核实|验证|满足)")
        self.assertEqual(route_events(output), [])
        self.assertEqual(sum(request.url.path.endswith("transit/") for request in maps.calls), 1)

    async def test_review_tokens_join_request_usage(self):
        decision = AIMessage(content="", tool_calls=[{"name": "RouteReplyDecision", "id": "review-decision",
            "args": {"approved": True, "route_matches": True, "request_matches": True,
                     "no_unsupported_claims": True, "reason": "内部审查信息不应对外输出"}}])
        reviewer = RouteReplyReviewer(ReviewUsageModel(responses=[with_usage(decision, 13)]))
        usage = RequestUsage(); context = current_usage.set(usage)
        try:
            async with AsyncExitStack() as stack:
                graph, _, maps = await self.graph(stack, [with_usage(route_call("route", **ROUTE_ARGS), 7),
                    with_usage(AIMessage(content="人民广场乘坐地铁2号线到虹桥火车站，约30分钟。"), 11)], reviewer=reviewer)
                output = await self.collect(graph)
            self.assertEqual(usage.snapshot(), expected_report(31, models=3, tools={"plan_transit_route": 1}, tencent={"place_search": 2, "transit": 1}))
            self.assertTrue(usage.token_reported)
            self.assertEqual(usage.missing_token_runs, set())
            self.assertEqual(sum(request.url.path.endswith("transit/") for request in maps.calls), 1)
            self.assertEqual(len(route_events(output)), 1)
            for internal in ("RouteReplyDecision", "no_unsupported_claims", "内部审查信息", "total_token"):
                self.assertNotIn(internal, str(output))
        finally:
            current_usage.reset(context)

    async def test_plain_route_request_cannot_publish_model_invented_route_without_tool_facts(self):
        async with AsyncExitStack() as stack:
            graph, _, _ = await self.graph(stack, [AIMessage(content="乘坐虚构的地铁999号线，现在保证通车。")])
            output = [item async for item in graph.stream(ChatRequest(messages=[], message="请规划上海人民广场到虹桥火车站的公交路线，怎么走？"))]
        self.assertNotIn("999", text(output))
        self.assertNotIn("保证通车", text(output))
        self.assertEqual(route_events(output), [])
        self.assertTrue(text(output).strip())

    async def test_route_like_answer_is_reviewed_even_when_request_does_not_match_route_regex(self):
        reviewer = SimpleNamespace(review=AsyncMock(return_value=False), review_general=AsyncMock(return_value=False))
        async with AsyncExitStack() as stack:
            graph, _, _ = await self.graph(stack, [AIMessage(content="直接坐虚构的地铁999号线，保证能到。")], reviewer=reviewer)
            output = [item async for item in graph.stream(ChatRequest(messages=[], message="上海火车站去浦东机场，坐几号地铁"))]
        self.assertNotIn("999", text(output)); self.assertNotIn("保证能到", text(output))
        self.assertEqual(route_events(output), [])
        self.assertEqual(reviewer.review_general.await_count, 1)
        reviewer.review.assert_not_awaited()

    async def test_human_confirmation_retains_route_requirement_instead_of_bypassing_route_review(self):
        reviewer = SimpleNamespace(review=AsyncMock(return_value=False), review_general=AsyncMock(return_value=True))
        async with AsyncExitStack() as stack:
            graph, _, _ = await self.graph(stack, [ask_call("confirm", [text_field("origin_address", "起点地址")]),
                AIMessage(content="无需查询，乘坐虚构地铁999号线即可。")], reviewer=reviewer)
            first = [item async for item in graph.stream(ChatRequest(messages=[], message="请规划公交路线，怎么走？"))]
            paused = next(item for item in first if isinstance(item, InputRequired))
            output = [item async for item in graph.stream(ChatRequest(messages=[], message="提交确认", resume_token=paused.resume_token,
                human_input={"action": "submit", "values": {"origin_address": "上海市人民大道185号"}}))]
        self.assertNotIn("999", text(output))
        self.assertEqual(route_events(output), [])
        reviewer.review_general.assert_not_awaited()
        self.assertTrue(text(output).strip())

    async def test_same_ambiguous_map_request_reentered_through_primary_tool_does_not_query_map_twice(self):
        traffic, maps = RoutingFixture(), MapFixture()
        traffic.start = []; maps.ambiguous = True
        async with AsyncExitStack() as stack:
            graph, _, maps = await self.graph(stack, [route_call("route", **ROUTE_ARGS),
                route_call("retry", **ROUTE_ARGS)], traffic=traffic, maps=maps)
            output = await self.collect(graph)
        self.assertEqual(len(maps.calls), 2)
        self.assertFalse(any(request.url.path.endswith("transit/") for request in maps.calls))
        self.assertRegex(text(output), r"(?:不能|无法|未能|暂未).*(?:确定|确认|核实|查到)")
        self.assertEqual(route_events(output), [])


if __name__ == "__main__":
    unittest.main()
