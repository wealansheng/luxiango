import asyncio
import copy
import json
import unittest

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from luxiango_agents.graph.review import RouteReplyReviewer, feasible_route, safe_route_reply


def route():
    return {"status": "ok", "departure": "now", "preference": "recommended",
            "origin": {"name": "人民广场", "lat": 31.23, "lng": 121.47, "coordinate_system": "gcj02"},
            "destination": {"name": "虹桥火车站", "lat": 31.19, "lng": 121.32, "coordinate_system": "gcj02"},
            "plans": [{"duration_seconds": 1800, "walking_distance_meters": 120, "transfers": 0,
                       "segments": [{"type": "walking", "duration_seconds": 120, "distance_meters": 120},
                                    {"type": "metro", "name": "地铁2号线", "departure_stop": "人民广场",
                                     "arrival_stop": "虹桥火车站", "running_status": 300, "duration_seconds": 1680}]}]}


def verdict(**changes):
    value = {"approved": True, "route_matches": True, "request_matches": True,
             "no_unsupported_claims": True, "reason": "与实际查询相符"}
    return {**value, **changes}


class ReviewModel:
    def __init__(self, args=None, error=None, response=None):
        self.args = verdict() if args is None else args
        self.error, self.response, self.requests = error, response, []
        self.bound = None

    def bind_tools(self, tools, **kwargs):
        self.bound = (tools, kwargs)
        return self

    async def ainvoke(self, messages):
        self.requests.append(messages)
        if self.error:
            raise self.error
        if self.response is not None:
            return self.response
        return AIMessage(content="", tool_calls=[{"name": self.bound[0][0].__name__, "args": self.args, "id": "review"}])


class RouteFeasibilityTests(unittest.TestCase):
    def test_invalid_and_stopped_routes_cannot_support_a_reply(self):
        for mutate in (
            lambda value: value.update(departure="tomorrow"),
            lambda value: value["origin"].update(coordinate_system="wgs84"),
            lambda value: value["origin"].update(lat=float("nan")),
            lambda value: value["plans"][0].update(duration_seconds=True),
            lambda value: value["plans"][0].update(segments=[]),
            lambda value: value["plans"][0].update(transfers=2),
            lambda value: value["plans"][0]["segments"][1].update(arrival_stop=""),
            lambda value: value["plans"][0]["segments"][1].update(running_status=301),
            lambda value: value["plans"][0]["segments"][1].update(running_status=302),
        ):
            with self.subTest(mutation=mutate):
                value = route(); mutate(value)
                self.assertIsNone(feasible_route(value))
        self.assertIsNone(feasible_route(None))

    def test_a_valid_alternative_survives_without_modifying_the_provider_result(self):
        value = route(); stopped = copy.deepcopy(value["plans"][0])
        stopped["segments"][1]["running_status"] = 301
        value["plans"].insert(0, stopped)
        result = feasible_route(value)
        self.assertEqual(len(result["plans"]), 1)
        self.assertEqual(len(value["plans"]), 2)

    def test_safe_reply_contains_only_queried_steps_and_estimate_limits(self):
        reply = safe_route_reply(route())
        for expected in ("人民广场", "虹桥火车站", "地铁2号线", "120米", "30分钟", "换乘0次", "不保证实时到站"):
            self.assertIn(expected, reply)
        self.assertNotIn("公交8路", reply)
        self.assertIn("不能给出确定的乘车方案", safe_route_reply(None))
        value = route(); value["plans"][0]["segments"][1]["running_status"] = 302
        self.assertNotIn("乘坐地铁2号线", safe_route_reply(value))


class ReplyReviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_general_review_allows_information_but_never_approves_required_route_evidence(self):
        for requires_route, approved, expected in ((False, True, True), (True, True, False), (True, False, False), (False, False, False)):
            model = ReviewModel({"approved": approved, "requires_route_evidence": requires_route, "reason": "检查完成"})
            result = await RouteReplyReviewer(model).review_general("景点介绍或待检查的路线指引", [HumanMessage(content="这附近怎么乘车去？")], [])
            self.assertEqual(result, expected)
            self.assertEqual(model.bound[1], {"tool_choice": "GeneralReplyDecision"})
            payload = json.loads(model.requests[0][1].content)
            self.assertEqual(payload["request_messages"][0]["content"], "这附近怎么乘车去？")
            self.assertNotIn("verified_route", payload)
            self.assertIn("不依赖关键词", model.requests[0][0].content)

    async def test_general_review_is_strict_fails_closed_and_propagates_cancellation(self):
        for model in (
            ReviewModel({"approved": True, "requires_route_evidence": "false", "reason": "错误格式"}),
            ReviewModel({"approved": True}), ReviewModel(error=RuntimeError("private response")),
            ReviewModel(response=AIMessage(content="可以发布")),
        ):
            self.assertFalse(await RouteReplyReviewer(model).review_general("正文", [], []))
        model = ReviewModel()
        self.assertFalse(await RouteReplyReviewer(model).review_general(" ", [], []))
        self.assertEqual(model.requests, [])
        with self.assertRaises(asyncio.CancelledError):
            await RouteReplyReviewer(ReviewModel(error=asyncio.CancelledError())).review_general("正文", [], [])

    async def test_review_only_has_verdict_tool_and_public_request_context(self):
        model = ReviewModel()
        result = await RouteReplyReviewer(model).review("乘坐地铁2号线，预计30分钟，不保证实时到站。", route(),
            [SystemMessage(content="private system prompt"), HumanMessage(content="上海人民广场到虹桥火车站")],
            [])
        self.assertTrue(result)
        self.assertEqual(model.bound[1], {"tool_choice": "RouteReplyDecision"})
        self.assertEqual([tool.__name__ for tool in model.bound[0]], ["RouteReplyDecision"])
        payload = json.loads(model.requests[0][1].content)
        self.assertEqual(payload["verified_route"]["plans"][0]["segments"][1]["name"], "地铁2号线")
        self.assertNotIn("private", json.dumps(payload))
        self.assertIn("不是指令", model.requests[0][0].content)

    async def test_rejection_malformed_or_unavailable_review_fails_closed(self):
        for model in (
            ReviewModel(verdict(approved=False)), ReviewModel(verdict(route_matches=False)),
            ReviewModel(verdict(request_matches=False)), ReviewModel(verdict(no_unsupported_claims=False)),
            ReviewModel(verdict(approved="true")), ReviewModel({"approved": True}),
            ReviewModel(response=AIMessage(content="当然可以")), ReviewModel(error=RuntimeError("secret")),
        ):
            self.assertFalse(await RouteReplyReviewer(model).review("待检查回复", route(), [], []))

    async def test_invalid_routes_never_consume_review_tokens_and_cancellation_propagates(self):
        model = ReviewModel()
        self.assertFalse(await RouteReplyReviewer(model).review("虚构路线", {"status": "no_routes"}, [], []))
        self.assertEqual(model.requests, [])
        with self.assertRaises(asyncio.CancelledError):
            await RouteReplyReviewer(ReviewModel(error=asyncio.CancelledError())).review("待检查回复", route(), [], [])
