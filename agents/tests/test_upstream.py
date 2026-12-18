"""Protocol reference vectors and complete new queries against a simulated upstream."""
import asyncio
import json
import time
import unittest
from unittest.mock import patch

import httpx
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import ValidationError

from luxiango_agents.errors import ChatError
from luxiango_agents.location import Location, executing_location, wgs_point
from luxiango_agents.providers.upstream import ChelaileUpstream, signature, envelope, route_result
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.graph.review import _review_context
from luxiango_agents.graph import ChatGraph
from luxiango_agents.config import Settings
from luxiango_agents.schemas import ChatRequest
from test_stages import ScriptedAgents
from test_human import ask_call, text_field
from stage_fixtures import completion


def location(**changes):
    return {"latitude": 31.23, "longitude": 121.47, "coordinate_system": "wgs84", "accuracy_meters": 25.,
            "captured_at": time.time(), **changes}


class ProtocolTests(unittest.TestCase):
    def test_node_reference_vectors(self):
        self.assertEqual(signature({"cityId": "034", "key": "人民广场"}), "87bcc8b7f95a64645f1af0db34c81bb4")
        self.assertNotEqual(signature({"key": "人民广场", "cityId": "034"}), "87bcc8b7f95a64645f1af0db34c81bb4")
        ciphertext = "n3pSqF8iq8nUmsh3isq0NYVSQsgFlN54W9IEG6l8PPUENTqMQoLhZy5xl7SWIlrr"
        self.assertEqual(envelope('prefix'+json.dumps({"jsonr": {"data": {"encryptResult": ciphertext}}})+'suffix'),
                         {"result": {"lines": [], "stations": [], "pois": []}})
        self.assertEqual(envelope('callback({"jsonr":{"data":{"text":"a}b"}}})'), {"text": "a}b"})

    def test_location_range_freshness_and_gcj_conversion(self):
        for changes in ({"latitude": float("nan")}, {"longitude": 181.}, {"captured_at": time.time()-301}, {"coordinate_system": "gcj02"}):
            with self.assertRaises(ValidationError): Location.model_validate(location(**changes))
        a, b = wgs_point(39.908823, 116.39747, "gcj")
        self.assertAlmostEqual(a, 39.907422, places=5)
        self.assertAlmostEqual(b, 116.391227, places=5)
        self.assertEqual(wgs_point(31.23, 121.47, "wgs"), (31.23, 121.47))

    def test_route_missing_via_stops_and_first_last_survive_port(self):
        line = {"name": "地铁2号线", "lineType": 1, "departure_stop": {"name": "A"}, "arrival_stop": {"name": "B"}, "station_start_time": "0530"}
        result = route_result({"route": {"transits": [{"duration": "120", "segments": [{"bus": {"buslines": [line]}}]}]}})
        segment = result["plans"][0]["segments"][0]
        self.assertNotIn("viaStops", segment)
        self.assertEqual(segment["startTime"], "05:30")

    def test_general_reviewer_receives_actual_tool_evidence(self):
        data = _review_context("车还有两分钟", [HumanMessage(content="最近来车"), ToolMessage(content='{"buses":[{"eta":120}]}', tool_call_id="1")], [])
        self.assertIn('"eta":120', data["query_evidence"][0])


class UpstreamQueries(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.no_eta = self.empty = False
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self.respond))
        self.upstream = ChelaileUpstream(self.client)
        self.provider = ChelaileProvider(self.upstream)

    async def asyncTearDown(self):
        await self.client.aclose()

    def respond(self, request):
        self.requests.append(request)
        p = dict(request.url.params)
        sign = p.pop("cryptoSign")
        self.assertEqual(sign, signature(p))
        if "getLocationByGps" in request.url.path:
            return httpx.Response(200, json={"regeocode": {"addressComponent": {"city": [], "province": "上海市"}}})
        if "nSearch" in request.url.path:
            raw = {"result": {"lines": [
                {"name": "71路", "lineNo": "71", "lineId": "out", "direction": 0, "startSn": "A", "endSn": "B"},
                {"name": "71路", "lineNo": "71", "lineId": "back", "direction": 1, "startSn": "B", "endSn": "A"}],
                "stations": [], "pois": [{"sn1": "人民广场", "sn1Address": "上海人民广场", "lat": 31.23, "lng": 121.47}]}}
        elif "encryptedLineDetail" in request.url.path:
            raw = {"line": {"lineId": p["lineId"], "name": "71路", "endSn": "B", "firstTime": "0530"},
                   "stations": [{"sn": "测试站", "sId": "s1", "order": 17}, {"sn": "终点", "order": 29}]}
        elif "busList" in request.url.path:
            self.assertEqual(p["targetOrder"], "17")
            self.assertEqual(p["stationName"], "测试站")
            raw = {"buses": [] if self.empty else [{"busId": "bus1", "nextStationName": "下一站", "travels": [] if self.no_eta else [{"travelTime": 120, "arrivalTime": 1000}]}]}
        elif "encryptedHomePage" in request.url.path:
            raw = {"nearSts": [{"sId": "s1", "sn": "测试站", "distance": 60, "lines": []}]}
        else:
            raise AssertionError(request.url.path)
        return httpx.Response(200, json={"jsonr": {"data": raw}})

    async def test_cities_are_packaged_and_preserve_leading_zero(self):
        result = await self.provider.list_cities("上海")
        self.assertEqual(result["cities"][0]["cityId"], "034")
        self.assertEqual(self.requests, [])

    async def test_direction_confirmation_then_nearest_bus_uses_real_order(self):
        result = await self.provider.nearest_bus("上海", "71路", "测试站")
        self.assertEqual(result["status"], "needs_clarification")
        self.assertEqual({c["endSn"] for c in result["candidates"]}, {"A", "B"})
        result = await self.provider.nearest_bus("上海", "71路", "测试站", "B")
        self.assertEqual(result["buses"][0]["eta"]["travelTime"], 120)
        self.assertEqual(self.upstream.health()["status"], "ok")

    async def test_no_eta_and_no_buses_are_distinct(self):
        self.no_eta = True
        result = await self.provider.nearest_bus("上海", "71路", "测试站", "B")
        self.assertIsNone(result["buses"][0]["eta"])
        self.empty = True
        self.assertEqual((await self.provider.nearest_bus("上海", "71路", "测试站", "B"))["status"], "no_buses")

    async def test_gps_resolves_city_and_manual_place_overrides_location(self):
        token = executing_location.set(location())
        try:
            self.assertEqual((await self.provider.nearby_stops())["status"], "ok")
            self.assertIn("getLocationByGps", self.requests[0].url.path)
            self.assertEqual((await self.provider.nearby_stops("北京"))["status"], "needs_clarification")
            result = await self.provider.nearby_stops("上海", "人民广场")
            self.assertEqual(result["location_source"], "specified_place")
            self.assertNotEqual(float(self.requests[-1].url.params["lng"]), 121.47)
        finally:
            executing_location.reset(token)
        self.assertEqual((await self.provider.nearby_stops())["field"], "location")

    async def test_unrelated_line_not_silently_selected(self):
        self.assertEqual((await self.provider.line_detail("上海", "999路", "B"))["status"], "needs_clarification")

    async def test_faults_and_response_budget_report_unavailable(self):
        for response in (httpx.Response(503), httpx.Response(200, text="broken")):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as client:
                adapter = ChelaileUpstream(client)
                with self.assertRaises(ChatError): await adapter.query("/v1/search", {"city_id": "034", "keyword": "71"})
                self.assertEqual(adapter.health()["status"], "unavailable")
        with patch("luxiango_agents.providers.upstream.LIMIT", 8):
            with self.assertRaises(ChatError): await self.upstream.query("/v1/search", {"city_id": "034", "keyword": "71"})


class LocationGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_location_survives_human_pause_then_clears_for_next_request(self):
        seen = []
        @tool
        async def nearby_stops() -> dict:
            """Read request position for testing."""
            seen.append(executing_location.get())
            return {"status": "empty"}
        @tool
        async def request_human_input(question: str, card: dict) -> dict:
            """Ask for city."""
            return {}
        @tool
        async def plan_transit_route() -> dict:
            """Unused route tool to identify the scripted planning role."""
            raise AssertionError("not a route query")
        call = lambda identifier: AIMessage(content="",tool_calls=[{"name":"nearby_stops","args":{},"id":identifier}])
        model = ScriptedAgents(analyze=[completion("submit_analysis") for _ in range(3)],
            plan=[ask_call("city", [text_field("city")]), call("gps"), AIMessage(content="完成"), call("plain"), AIMessage(content="完成")])
        graph = ChatGraph(model,[nearby_stops,request_human_input,plan_transit_route],Settings(_env_file=None))
        paused = [event async for event in graph.stream(ChatRequest(messages=[],message="附近",location=location()))]
        resumed = [event async for event in graph.stream(ChatRequest(messages=[],message="上海",resume_token=paused[0].resume_token))]
        self.assertTrue(resumed)
        # Consume a new independent request; it must not inherit the paused request's location.
        output = [event async for event in graph.stream(ChatRequest(messages=[],message="其他查询"))]
        self.assertTrue(output)
        self.assertEqual(seen[0]["latitude"],31.23)
        self.assertIsNone(seen[1])
        self.assertIsNone(executing_location.get())
