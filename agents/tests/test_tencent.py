import asyncio
import copy
import json
import logging
import unittest
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.events import BusinessEvent
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.main import create_app
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.providers.tencent import TencentMapProvider
from luxiango_agents.providers.transit import TransitPlanner
from luxiango_agents.route_event import public_route
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from test_human import ask_call, route_call, text_field
from test_routing import PlanningModel, RoutingFixture


class MapFixture:
    def __init__(self):
        self.calls = []
        self.ambiguous = False
        self.error = False
        self.error_code = 120
        self.empty = False
        self.invalid_coordinates = False
        self.route = {"duration": 30, "distance": 20000, "steps": [
            {"mode": "WALKING", "duration": 2, "distance": 120},
            {"mode": "TRANSIT", "lines": [{"vehicle": "SUBWAY", "title": "地铁2号线", "station_count": 8,
                "duration": 28, "distance": 19880, "running_status": 300,
                "geton": {"title": "人民广场"}, "getoff": {"title": "虹桥火车站"}}]}]}

    def handler(self, request):
        self.calls.append(request)
        if self.error:
            return httpx.Response(200, json={"status": self.error_code, "message": "secret key diagnostics"})
        if request.url.path == "/ws/place/v1/search":
            query = request.url.params["keyword"]
            item = {"type": 2, "title": query, "address": "黄浦区人民大道185号" if query == "人民广场" else "闵行区",
                "location": {"lat": 31.228825 if query == "人民广场" else 31.193918, "lng": 121.474948},
                "ad_info": {"city": "上海市", "district": "黄浦区"}}
            if self.invalid_coordinates:
                item["location"]["lat"] = 100
            values = [item]
            if self.ambiguous and query == "人民广场":
                values.append({**item, "address": "浦东新区另一地址", "location": {"lat": 31.5, "lng": 121.5}})
            return httpx.Response(200, json={"status": 0, "data": values})
        if request.url.path == "/ws/direction/v1/transit/":
            return httpx.Response(200, json={"status": 0, "result": {"routes": [] if self.empty else [self.route]}})
        raise AssertionError(request.url.path)

    def client(self):
        return httpx.AsyncClient(base_url="https://apis.map.qq.com", transport=httpx.MockTransport(self.handler))


async def collect(graph, **args):
    return [item async for item in graph.stream(ChatRequest(messages=[], message="上海人民广场到虹桥火车站", **args))]


class TencentTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_endpoints_real_transit_contract_units_and_preferences(self):
        fixture = MapFixture()
        async with fixture.client() as client:
            result = await TencentMapProvider(client, "fixture-secret").plan_route("上海", "人民广场", "虹桥火车站", "less_walking")
        searches = [request for request in fixture.calls if request.url.path.endswith("search")]
        self.assertTrue(all(request.url.params["boundary"] == "region(上海,0)" for request in searches))
        route = fixture.calls[-1]
        self.assertEqual(route.url.params["from"], "31.228825,121.474948")
        self.assertEqual(route.url.params["policy"], "LEAST_WALKING")
        self.assertEqual(route.url.params["key"], "fixture-secret")
        self.assertEqual(result["plans"][0]["duration_seconds"], 1800)
        self.assertEqual(result["plans"][0]["segments"][1]["duration_seconds"], 1680)
        self.assertEqual(result["plans"][0]["walking_distance_meters"], 120)
        self.assertEqual(result["plans"][0]["transfers"], 0)
        self.assertIsNone(result["plans"][0]["segments"][1]["via_stops"])
        self.assertEqual(result["plans"][0]["segments"][1]["station_count"], 8)
        self.assertNotIn("fixture-secret", json.dumps(result))

    async def test_map_ambiguity_pauses_before_route_then_confirmed_address_resumes(self):
        traffic, maps = RoutingFixture(), MapFixture()
        traffic.start = []
        maps.ambiguous = True
        responses = [route_call("first", city="上海", origin="人民广场", destination="虹桥火车站"),
            ask_call("confirm", [text_field("address")]),
            route_call("second", city="上海", origin="人民广场", destination="虹桥火车站", origin_address="黄浦区人民大道185号"),
            AIMessage(content="按确认的地点乘坐地铁2号线。")]
        async with traffic.client() as client, maps.client() as map_client:
            graph = ChatGraph(PlanningModel(responses=responses), create_tools(ChelaileProvider(client), TencentMapProvider(map_client, "fixture")),
                Settings(_env_file=None))
            paused = (await collect(graph))[0]
            self.assertIsInstance(paused, InputRequired)
            self.assertFalse(any(request.url.path.endswith("transit/") for request in maps.calls))
            result = await collect(graph, resume_token=paused.resume_token,
                human_input={"action": "submit", "values": {"address": "黄浦区人民大道185号"}})
        self.assertTrue(any(isinstance(item, BusinessEvent) and item.name == "route" for item in result))

    async def test_missing_primary_station_uses_map_without_any_online_search(self):
        traffic, maps = RoutingFixture(), MapFixture()
        traffic.start = []
        model = PlanningModel(responses=[route_call("fallback", city="上海", origin="人民广场", destination="虹桥火车站"),
            AIMessage(content="乘坐地铁2号线。")])
        async with traffic.client() as client, maps.client() as map_client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client), TencentMapProvider(map_client, "fixture")), Settings(_env_file=None))
            output = await collect(graph)
        route = next(item.data for item in output if isinstance(item, BusinessEvent) and item.name == "route")
        self.assertEqual(route["duration_seconds"], 1800)
        self.assertEqual(route["lines"], ["地铁2号线"])
        self.assertEqual("".join(item for item in output if isinstance(item, str)), "乘坐地铁2号线。")

    async def test_primary_success_same_place_and_ambiguity_do_not_call_map(self):
        for value in ({"status": "ok", "plans": [1]}, {"status": "same_place"},
                      {"status": "needs_clarification", "reason": "ambiguous_place"}):
            primary, maps = AsyncMock(), AsyncMock()
            primary.plan_route.return_value = value
            self.assertEqual(await TransitPlanner(primary, maps).plan_route("上海", "起点", "终点"), value)
            maps.plan_route.assert_not_called()

    async def test_no_coverage_no_route_or_primary_failure_try_map(self):
        for state in ("no_coverage", "no_routes", "empty", "error"):
            primary, maps = AsyncMock(), AsyncMock()
            if state == "error":
                primary.plan_route.side_effect = ChatError("TRANSIT_UNAVAILABLE", "内部诊断")
            else:
                primary.plan_route.return_value = {"status": state}
            maps.plan_route.return_value = {"status": "ok", "plans": [{"duration_seconds": 600}]}
            value = await TransitPlanner(primary, maps).plan_route("上海", "起点", "终点")
            self.assertNotIn("supplemental_search", value)
            self.assertEqual(value["primary_status"], state if state != "error" else "unavailable")
            maps.plan_route.assert_awaited_once()

    async def test_map_timeout_cancels_work_and_reports_safe_failure(self):
        primary, maps = AsyncMock(), AsyncMock()
        primary.plan_route.return_value = {"status": "no_coverage"}
        cancelled = asyncio.Event()
        async def slow(*args):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()
        maps.plan_route.side_effect = slow
        value = await TransitPlanner(primary, maps, .01).plan_route("上海", "起点", "终点")
        self.assertTrue(cancelled.is_set())
        self.assertEqual(value["status"], "unavailable")
        self.assertEqual(value["map_fallback"], "unavailable")
        self.assertEqual(value["error_code"], "MAP_TIMEOUT")
        self.assertIn("超时", value["message"])

    async def test_map_empty_results_invalid_coordinates_and_stopped_lines_do_not_fabricate_routes(self):
        maps = MapFixture()
        async with maps.client() as client:
            provider = TencentMapProvider(client, "fixture")
            maps.invalid_coordinates = True
            value = await provider.plan_route("上海", "人民广场", "虹桥火车站")
            self.assertEqual(value["reason"], "place_not_found")
            self.assertFalse(any(request.url.path.endswith("transit/") for request in maps.calls))
            maps.invalid_coordinates = False
            maps.empty = True
            self.assertEqual((await provider.plan_route("上海", "人民广场", "虹桥火车站"))["status"], "no_routes")
            maps.empty = False
            maps.route["steps"][1]["lines"][0]["running_status"] = 303
            with self.assertRaises(ChatError):
                await provider.plan_route("上海", "人民广场", "虹桥火车站")

    async def test_errors_and_httpx_logs_do_not_expose_keys_or_raw_diagnostics(self):
        for response in (httpx.Response(429, text="secret diagnostic"), httpx.Response(200, text="not JSON"),
                         httpx.Response(200, json={"status": 120, "message": "secret diagnostic"})):
            async with httpx.AsyncClient(base_url="https://apis.map.qq.com", transport=httpx.MockTransport(lambda _: response)) as client:
                with self.assertLogs("httpx", level="INFO") as logs:
                    with self.assertRaises(ChatError) as error:
                        await TencentMapProvider(client, "private-test-key").resolve("上海", "人民广场", "", "origin")
                self.assertNotIn("private-test-key", str(logs.output))
                self.assertNotIn("secret diagnostic", error.exception.message)

    async def test_route_events_never_copy_unverified_coordinates_or_private_fields(self):
        maps = MapFixture()
        async with maps.client() as client:
            result = await TencentMapProvider(client, "fixture").plan_route("上海", "人民广场", "虹桥火车站")
        result["private"] = "credential"
        public = public_route(result)
        self.assertNotIn("private", public)
        self.assertEqual(public["destination"]["name"], "虹桥火车站")
        for bad in (float("nan"), 100):
            changed = copy.deepcopy(result)
            changed["origin"]["lat"] = bad
            self.assertIsNone(public_route(changed))
        result["origin"]["coordinate_system"] = "wgs84"
        self.assertIsNone(public_route(result))


class MapReadinessTests(unittest.TestCase):
    def test_transit_tools_have_no_online_search_capability(self):
        tools = create_tools(AsyncMock(), AsyncMock())
        self.assertEqual({tool.name for tool in tools}, {"list_cities", "search_transit", "plan_transit_route", "plan_map_route", "request_human_input", "nearby_stops", "line_detail", "nearest_bus"})

    def test_readiness_no_longer_requires_a_search_provider(self):
        settings = Settings(_env_file=None, agent_api_token="fixture", model_api_key="fixture")
        self.assertTrue(settings.ready)
        self.assertNotIn("bocha_api_key", Settings.model_fields)
        self.assertNotIn("web_search_enabled", Settings.model_fields)

    def test_optional_configuration_is_local_only_and_health_does_not_query_upstream(self):
        from test_chat import FakeGraph
        settings = Settings(_env_file=None, tencent_map_enabled=True, tencent_map_key="",
            agent_api_token="fixture", model_api_key="fixture")
        self.assertFalse(settings.ready)
        with TestClient(create_app(settings, FakeGraph())) as client:
            response = client.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()["tencent_map"]["enabled"])
        self.assertFalse(response.json()["tencent_map"]["configured"])
        self.assertEqual(response.json()["tencent_map"]["status"], "not_configured")
        self.assertNotIn("web_search", response.json())

    def test_readiness_reports_map_status_when_model_is_not_configured(self):
        settings = Settings(_env_file=None, tencent_map_enabled=True, tencent_map_key="fixture-only",
            agent_api_token="fixture", model_api_key="")
        self.assertFalse(settings.ready)
        with TestClient(create_app(settings)) as client:
            response = client.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()["tencent_map"]["enabled"])
        self.assertTrue(response.json()["tencent_map"]["configured"])
        self.assertEqual(response.json()["tencent_map"]["status"], "not_checked")
