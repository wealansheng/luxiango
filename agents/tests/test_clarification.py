"""Regression: a named origin is a search input, not a missing text field."""
import json
import unittest

import httpx
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from luxiango_agents.config import Settings
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.clarification import named_route, prepare_card, apply_address_hints
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from stage_fixtures import completion
from test_human import ask_call, text_field, route_call
from test_stages import ScriptedAgents, handoff
from test_routing import place, plan


class ClarificationTests(unittest.TestCase):
    def test_explicit_names_are_hints_not_a_new_query_or_a_city_assumption(self):
        for text in ("振华苑去往金湖广场", "振华苑怎么去金湖广场", "从振华苑到金湖广场"):
            self.assertEqual(named_route([HumanMessage(content=text)]), {"origin":"振华苑","destination":"金湖广场"})
        self.assertEqual(named_route([HumanMessage(content="你好")]), {})

    def test_edit_or_other_input_cannot_reactivate_old_origin(self):
        first=HumanMessage(content="振华苑去往金湖广场")
        self.assertNotIn("origin",named_route([first,HumanMessage(content="换个起点")]))
        self.assertEqual(named_route([first,HumanMessage(content="起点：其他：南宁站")])["origin"],"南宁站")
        self.assertEqual(named_route([first,HumanMessage(content="出发地所在区：西乡塘")])["origin"],"振华苑")

    def test_premature_endpoint_fields_removed_while_missing_city_is_retained(self):
        card={"title":"出发地与目的地","fields":[text_field("city","城市"),text_field("origin_name","出发地所在区"),text_field("destination","目的地")]}
        fixed,removed=prepare_card(card,[HumanMessage(content="振华苑去往金湖广场")])
        self.assertTrue(removed)
        self.assertEqual([field["key"] for field in fixed["fields"]],["city"])

    def test_old_address_hint_does_not_apply_to_a_changed_origin(self):
        args={"origin":"南宁站","destination":"金湖广场"}
        result=apply_address_hints(args,[{"endpoint":"origin","address_hint":"西乡塘"}],{"origin":"振华苑"})
        self.assertNotIn("origin_address",result)


class NamedRouteFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_city_is_collected_then_real_candidates_are_selected_and_carried_into_query(self):
        calls=[]
        def respond(request):
            calls.append(request)
            if request.url.path=="/v1/cities":
                return httpx.Response(200,json={"cities":[{"cityId":"123","cityName":"南宁"}]})
            if request.url.path=="/v1/search":
                pois=([place("振华苑",22.83,108.3,"南宁市西乡塘区科园大道"),place("振华苑",22.81,108.4,"南宁市青秀区另一地址")]
                      if request.url.params["keyword"]=="振华苑" else [place("金湖广场",22.81,108.37,"南宁市青秀区金湖路")])
                return httpx.Response(200,json={"lines":[],"stations":[],"pois":pois})
            if request.url.path=="/v1/transit/plan":
                return httpx.Response(200,json={"plans":[plan()]})
            raise AssertionError(request.url.path)
        model=ScriptedAgents(analyze=[ask_call("premature",[text_field("city","城市"),text_field("origin_name","出发地所在区"),text_field("destination","目的地")]),
                                      completion("submit_analysis"),completion("submit_analysis")],
            plan=[route_call("search",city="南宁",origin="振华苑",destination="金湖广场"),
                  ask_call("bad-text",[text_field("origin","出发地")]),
                  route_call("chosen",city="南宁",origin="振华苑",destination="金湖广场")])
        async with httpx.AsyncClient(base_url="http://fixture",transport=httpx.MockTransport(respond)) as client:
            graph=ChatGraph(model,create_tools(ChelaileProvider(client)),Settings(_env_file=None))
            first=[value async for value in graph.stream(ChatRequest(messages=[],message="振华苑去往金湖广场"))]
            self.assertIsInstance(first[0],InputRequired)
            self.assertEqual(first[0].fields,["city"])
            self.assertEqual(calls,[])
            second=[value async for value in graph.stream(ChatRequest(messages=[],message="城市：南宁",resume_token=first[0].resume_token,
                human_input={"action":"submit","values":{"city":"南宁"}}))]
            self.assertIsInstance(second[0],InputRequired)
            field=second[0].card["fields"][0]
            self.assertEqual(field["type"],"single_select")
            self.assertEqual(field["options"][0]["description"],"南宁市西乡塘区科园大道")
            output=[value async for value in graph.stream(ChatRequest(messages=[],message="选择西乡塘候选",resume_token=second[0].resume_token,
                human_input={"action":"submit","values":{"origin":"candidate_0"}}))]
            self.assertFalse(any(isinstance(value,InputRequired) for value in output))
        executed=[message for role,messages,_ in model.logs for message in messages if isinstance(message,ToolMessage)]
        self.assertTrue(any(json.loads(message.content).get("origin",{}).get("address")=="南宁市西乡塘区科园大道" for message in executed))
        route_requests=[request for request in calls if request.url.path=="/v1/transit/plan"]
        self.assertEqual(len(route_requests),1)
        self.assertEqual(route_requests[0].url.params["origin_lat"],"22.83")
        context=handoff(next(messages for role,messages,_ in reversed(model.logs) if role=="plan"))
        self.assertEqual(context["named_route"]["origin"],"振华苑")
        self.assertEqual(context["confirmed_inputs"][-1]["address_hint"],"南宁市西乡塘区科园大道")
