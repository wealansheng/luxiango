import copy
import json
import unittest

import httpx
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.events import BusinessEvent
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from stage_fixtures import fixed_handoff


def place(name, lat, lng, address="黄浦区人民大道185号", gps="gcj"):
    return {"name": name, "lat": lat, "lng": lng, "address": address, "gpsType": gps}


def plan(duration=1800):
    return {"duration": duration, "walkingDistance": 120, "distance": 20000, "transitCount": 99,
            "segments": [{"type": "walking", "distance": 120, "duration": 100},
                         {"type": "bus", "lineType": 1, "name": "地铁2号线", "departureStop": "人民广场",
                          "arrivalStop": "虹桥火车站", "duration": 1700, "distance": 19880, "viaStops": 8}]}


class RoutingFixture:
    def __init__(self):
        self.calls = []
        self.start = [place("人民广场", 31.228825, 121.474948)]
        self.end = [place("虹桥火车站", 31.193918, 121.320123, "闵行区")]
        self.plans = [plan()]
        self.failure = False

    def handler(self, request):
        self.calls.append(request)
        path = request.url.path
        if path == "/v1/cities":
            return httpx.Response(200, json={"cities": [{"cityId": "034", "cityName": "上海"}]})
        if path == "/v1/search":
            values = self.start if request.url.params["keyword"] == "人民广场" else self.end
            return httpx.Response(200, json={"lines": [], "stations": [], "pois": values})
        if path == "/v1/transit/plan":
            return httpx.Response(504 if self.failure else 200, json={"plans": self.plans})
        raise AssertionError(f"Unexpected path {path}")

    def client(self):
        return httpx.AsyncClient(base_url="http://transit", transport=httpx.MockTransport(self.handler))


class RouteProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_named_route_uses_only_search_coordinates_and_preserves_city_id(self):
        fixture = RoutingFixture()
        async with fixture.client() as client:
            route = await ChelaileProvider(client).plan_route(" 上海市 ", "人民广场", "虹桥火车站", "less_walking")
        request = next(call for call in fixture.calls if call.url.path == "/v1/transit/plan")
        self.assertEqual(request.url.params["city_id"], "034")
        self.assertEqual(request.url.params["strategy"], "2")
        self.assertEqual(request.url.params["origin_lat"], "31.228825")
        self.assertEqual(request.url.params["dest_lng"], "121.320123")
        self.assertEqual(route["status"], "ok")
        self.assertEqual(route["plans"][0]["segments"][1]["type"], "metro")
        self.assertEqual(route["plans"][0]["transfers"], 0)  # Not the upstream's ambiguous transitCount.
        self.assertEqual(route["plans"][0]["walking_distance_meters"], 120)

    async def test_ambiguity_waits_for_user_and_address_selection_resolves_it(self):
        fixture = RoutingFixture()
        fixture.start.append(place("人民广场", 31.5, 121.5, "浦东新区另一地址"))
        async with fixture.client() as client:
            provider = ChelaileProvider(client)
            result = await provider.plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(result["status"], "needs_clarification")
            self.assertEqual(result["field"], "origin")
            self.assertEqual(len(result["candidates"]), 2)
            self.assertFalse(any(call.url.path == "/v1/transit/plan" for call in fixture.calls))
            selected = await provider.plan_route("上海", "人民广场", "虹桥火车站", origin_address="黄浦区人民大道185号")
            self.assertEqual(selected["status"], "ok")
            self.assertEqual(selected["origin"]["lat"], 31.228825)

    async def test_wgs_nan_and_missing_coordinates_are_not_sent_to_planner(self):
        for candidate in [place("人民广场", 31.2, 121.4, gps="wgs"), place("人民广场", "NaN", 121.4),
                          {"name": "人民广场", "gpsType": "gcj"}]:
            fixture = RoutingFixture()
            fixture.start = [candidate]
            async with fixture.client() as client:
                result = await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(result["status"], "needs_clarification")
            self.assertEqual(result["candidates"], [])
            self.assertFalse(any(call.url.path == "/v1/transit/plan" for call in fixture.calls))

    async def test_empty_routes_and_same_place_are_normal_business_results(self):
        fixture = RoutingFixture()
        fixture.plans = []
        async with fixture.client() as client:
            result = await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(result["status"], "no_routes")
            fixture.end = copy.deepcopy(fixture.start)
            fixture.calls.clear()
            result = await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(result["status"], "needs_clarification")  # Search cannot silently resolve an unrelated name.
            fixture.end = [place("虹桥火车站", 31.228825, 121.474948)]
            result = await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(result["status"], "same_place")
            self.assertFalse(any(call.url.path == "/v1/transit/plan" for call in fixture.calls))

    async def test_fastest_uses_recommended_candidates_then_sorts_without_bus_only_strategy(self):
        fixture = RoutingFixture()
        fixture.plans = [plan(3600), plan(1200), plan(1800), plan(2400)]
        async with fixture.client() as client:
            result = await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站", "fastest")
        request = next(call for call in fixture.calls if call.url.path == "/v1/transit/plan")
        self.assertEqual(request.url.params["strategy"], "0")
        self.assertEqual([plan["duration_seconds"] for plan in result["plans"]], [1200, 1800, 2400])
        self.assertTrue(any("不保证" in warning for warning in result["warnings"]))

    async def test_route_failure_and_malformed_segments_are_safe_errors(self):
        for failure, plans in [(True, []), (False, [{"duration": 10, "segments": []}]),
                               (False, [{"duration": 10, "segments": [{"type": "teleport"}]}])]:
            fixture = RoutingFixture()
            fixture.failure, fixture.plans = failure, plans
            async with fixture.client() as client:
                with self.assertRaises(ChatError) as error:
                    await ChelaileProvider(client).plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(error.exception.code, "TRANSIT_UNAVAILABLE")


class PlanningModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
<<<<<<< HEAD
        handoff = fixed_handoff(tools)
        return handoff if handoff is not None else self
=======
        choice = kwargs.get("tool_choice")
        if choice in {"RouteReplyDecision", "GeneralReplyDecision"}:
            # Separate review-model protocol substitute; do not consume planner/draft responses.
            verdict = ({"approved": True, "requires_route_evidence": False, "reason": "fixture approved"}
                       if choice == "GeneralReplyDecision" else {"approved": True, "route_matches": True, "request_matches": True,
                    "no_unsupported_claims": True, "reason": "fixture approved"})
            return FakeMessagesListChatModel(responses=[AIMessage(content="", tool_calls=[{
                "name": choice, "id": "review-fixture", "args": verdict}],
                usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})])
        return self
>>>>>>> dev


class RouteGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_skipped_calls_do_not_consume_query_budget(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[AIMessage(content="", tool_calls=[
            {"name": "plan_transit_route", "args": {"city": "上海", "origin": "人民广场", "destination": "虹桥火车站"},
             "id": "route", "type": "tool_call"},
            {"name": "search_transit", "args": {"city_id": "034", "keyword": "must-not-run"},
             "id": "skipped", "type": "tool_call"}]), AIMessage(content="路线完成。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            output = [item async for item in graph.stream(ChatRequest(messages=[], message="规划路线"))]
        self.assertEqual("".join(item for item in output if isinstance(item, str)), "路线完成。")
        self.assertFalse(any(call.url.params.get("keyword") == "must-not-run" for call in fixture.calls))

    async def test_planning_tool_flows_directly_to_streamed_answer(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[
            AIMessage(content="", tool_calls=[{"name": "plan_transit_route", "args": {
                "city": "上海", "origin": "人民广场", "destination": "虹桥火车站"},
                "id": "route", "type": "tool_call"}]),
            AIMessage(content="乘坐地铁2号线，从人民广场到虹桥火车站，预计约30分钟。"),
        ])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = [value async for value in graph.stream(ChatRequest(messages=[], message="上海怎么从人民广场去虹桥火车站"))]
            answer = "".join(value for value in output if isinstance(value, str))
            route = next(value.data for value in output if isinstance(value, BusinessEvent) and value.name == "route")
            self.assertEqual(route["origin"]["name"], "人民广场")
            self.assertEqual(route["destination"]["latitude"], 31.193918)
        self.assertIn("地铁2号线", answer)
        self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_ambiguous_route_skips_other_calls_and_keeps_tool_protocol_valid(self):
        from test_human import ask_call
        fixture = RoutingFixture()
        fixture.start.append(place("人民广场", 31.5, 121.5, "浦东新区"))
        model = PlanningModel(responses=[AIMessage(content="", tool_calls=[
            {"name": "plan_transit_route", "args": {"city": "上海", "origin": "人民广场", "destination": "虹桥火车站"},
             "id": "route", "type": "tool_call"},
            {"name": "search_transit", "args": {"city_id": "034", "keyword": "must-not-run"},
             "id": "extra", "type": "tool_call"}]), ask_call("confirm", question="请确认是哪个人民广场？")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = [part async for part in graph.stream(ChatRequest(messages=[], message="规划路线"))]
        self.assertEqual(len(output), 1)
        self.assertIsInstance(output[0], InputRequired)
        self.assertIn("请确认", output[0].question)
        self.assertFalse(any(call.url.path == "/v1/transit/plan" for call in fixture.calls))
        self.assertFalse(any(call.url.params.get("keyword") == "must-not-run" for call in fixture.calls))


if __name__ == "__main__":
    unittest.main()
