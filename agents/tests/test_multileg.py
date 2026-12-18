"""Every verified itinerary leg must survive planning, review and SSE publication."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from luxiango_agents.config import Settings
from luxiango_agents.events import BusinessEvent
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.review import RouteReplyReviewer
from luxiango_agents.human_schema import HumanInputRequest
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import RouteInput
from stage_fixtures import completion
from test_human import ask_call, route_call, text_field
from test_reply_review import ReviewModel, route
from test_stages import ScriptedAgents, handoff


def call(identifier, origin, destination, **kwargs):
    return route_call(identifier, city="上海", origin=origin, destination=destination, **kwargs)


class MultiLegTests(unittest.IsolatedAsyncioTestCase):
    def graph(self, model, reviewer=None):
        self.queries = []

        @tool(args_schema=RouteInput)
        async def plan_transit_route(city: str, origin: str, destination: str, preference: str = "recommended",
                                     origin_address: str = "", destination_address: str = "") -> dict:
            """Return already verified, deterministic route facts without external services."""
            self.queries.append((origin, destination, preference))
            result = route()
            points = {"A": (31.23, 121.47), "B": (31.19, 121.32), "C": (31.25, 121.51)}
            for key, name in (("origin", origin), ("destination", destination)):
                result[key].update(name=name, lat=points[name][0], lng=points[name][1])
            result.update(city=city, preference=preference)
            return result

        @tool(args_schema=HumanInputRequest)
        async def request_human_input(question: str, card: dict) -> dict:
            """Confirmation is intercepted by the graph before execution."""
            raise AssertionError("Human input must be handled by the graph")

        return ChatGraph(model, [plan_transit_route, request_human_input], Settings(_env_file=None), reply_reviewer=reviewer)

    async def collect(self, graph, **kwargs):
        return [item async for item in graph.stream(ChatRequest(messages=[], message="上海从A到B再到C的路线", **kwargs))]

    def legs(self, output):
        return [item.data for item in output if isinstance(item, BusinessEvent) and item.name == "route"]

    async def test_same_batch_queries_publish_each_leg_and_review_all_facts(self):
        batch = AIMessage(content="", tool_calls=[*call("ab", "A", "B").tool_calls, *call("bc", "B", "C").tool_calls])
        reviewer = SimpleNamespace(review_routes=AsyncMock(return_value=True))
        model = ScriptedAgents(plan=[batch])
        output = await self.collect(self.graph(model, reviewer))
        self.assertEqual([(item["origin"]["name"], item["destination"]["name"]) for item in self.legs(output)], [("A", "B"), ("B", "C")])
        self.assertEqual(self.queries, [("A", "B", "recommended"), ("B", "C", "recommended")])
        self.assertEqual(len(reviewer.review_routes.await_args.args[1]), 2)
        self.assertEqual(len(handoff(model.logs[-1][1])["verified_routes"]), 2)

    async def test_replanning_retains_earlier_leg_and_replaces_same_leg_in_place(self):
        model = ScriptedAgents(plan=[call("ab", "A", "B"), call("bc", "B", "C"), call("ab-update", "A", "B", preference="fastest")],
            integrate=[completion("submit_integration", next_action="replan", reason="补查第二段"),
                       completion("submit_integration", next_action="replan", reason="更新第一段偏好"), completion("submit_integration")])
        output = await self.collect(self.graph(model))
        legs = self.legs(output)
        self.assertEqual([leg["origin"]["name"] for leg in legs], ["A", "B"])
        self.assertEqual(legs[0]["preference"], "fastest")
        self.assertEqual(len(self.queries), 3)

    async def test_prior_leg_survives_confirmation_between_queries(self):
        model = ScriptedAgents(plan=[call("ab", "A", "B"), ask_call("ask", [text_field("meeting_place", "集合地点")]), call("bc", "B", "C")],
            integrate=[completion("submit_integration", next_action="replan", reason="确认后补查第二段"), completion("submit_integration")])
        graph = self.graph(model)
        paused = await self.collect(graph)
        self.assertEqual(self.legs(paused), [])
        output = await self.collect(graph, resume_token=paused[-1].resume_token,
            human_input={"action": "submit", "values": {"meeting_place": "B北门"}})
        self.assertEqual([leg["origin"]["name"] for leg in self.legs(output)], ["A", "B"])

    async def test_rejected_itinerary_does_not_publish_any_cards(self):
        batch = AIMessage(content="", tool_calls=[*call("ab", "A", "B").tool_calls, *call("bc", "B", "C").tool_calls])
        reviewer = SimpleNamespace(review_routes=AsyncMock(return_value=False))
        output = await self.collect(self.graph(ScriptedAgents(plan=[batch]), reviewer))
        self.assertEqual(self.legs(output), [])
        self.assertEqual(reviewer.review_routes.await_count, 2)

    async def test_reviewer_receives_each_leg_and_rejects_invalid_evidence(self):
        first, second = route(), copy.deepcopy(route())
        second["origin"] = copy.deepcopy(first["destination"])
        second["destination"].update(name="第三站", lat=31.3)
        model = ReviewModel()
        reviewer = RouteReplyReviewer(model)
        self.assertTrue(await reviewer.review_routes("逐段估算路线", [first, second], [], []))
        self.assertEqual(len(json.loads(model.requests[0][-1].content)["verified_routes"]), 2)
        second["status"] = "unavailable"
        self.assertFalse(await reviewer.review_routes("逐段估算路线", [first, second], [], []))
        self.assertEqual(len(model.requests), 1)
