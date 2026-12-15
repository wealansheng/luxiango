import asyncio
import json
import unittest

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired, PendingInputs
from luxiango_agents.main import create_app
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from test_routing import PlanningModel, RoutingFixture


def route_call(identifier, **args):
    return AIMessage(content="", id=identifier, tool_calls=[{
        "name": "plan_transit_route", "args": args, "id": identifier, "type": "tool_call"}])


def text_field(key, label=None, **extra):
    return {"key": key, "type": "text", "label": label or key, "required": True, "max_length": 100, "default": "", **extra}


def ask_call(identifier, fields=None, question="请补充信息", **card):
    return AIMessage(content="", id=identifier, tool_calls=[{
        "name": "request_human_input", "args": {"question": question,
        "card": {"title": "确认信息", "fields": fields or [text_field("origin", "起点")], **card}},
        "id": identifier, "type": "tool_call"}])


async def run(graph, message, token=None):
    return [value async for value in graph.stream(ChatRequest(messages=[], message=message, resume_token=token))]


class HumanGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_six_structured_confirmations_do_not_consume_business_quota_or_accumulate_planning_steps(self):
        fixture = RoutingFixture()
        questions = [ask_call(f"ask_{index}", [text_field(f"field_{index}", f"确认项目{index}")]) for index in range(6)]
        model = PlanningModel(responses=[*questions,
            route_call("route", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="确认完成，路线已规划。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)),
                              Settings(_env_file=None, max_tool_calls=1, max_planning_steps=1))
            paused = (await run(graph, "安排出行"))[0]
            for index in range(6):
                self.assertIsInstance(paused, InputRequired)
                self.assertEqual(fixture.calls, [])
                output = [value async for value in graph.stream(ChatRequest(messages=[], message="提交确认", resume_token=paused.resume_token,
                    human_input={"action": "submit", "values": {f"field_{index}": "已确认"}}))]
                if index < 5:
                    paused = output[0]
            self.assertEqual("".join(item for item in output if isinstance(item, str)), "确认完成，路线已规划。")
            self.assertEqual(len(graph.checkpointer.storage), 0)
        self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_confirmation_after_exhausting_queries_is_allowed_and_resume_gets_fresh_query_budget(self):
        fixture = RoutingFixture()
        fixture.start.append({**fixture.start[0], "address": "另一地址", "lat": 31.5})
        model = PlanningModel(responses=[
            route_call("ambiguous", city="上海", origin="人民广场", destination="虹桥火车站"),
            ask_call("confirm", [text_field("address", "具体地址")]),
            route_call("resolved", city="上海", origin="人民广场", destination="虹桥火车站", origin_address="黄浦区人民大道185号"),
            AIMessage(content="路线已规划。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            paused = (await run(graph, "规划路线"))[0]
            self.assertIsInstance(paused, InputRequired)
            output = await run(graph, "选择黄浦区人民大道185号", paused.resume_token)
        self.assertEqual("".join(item for item in output if isinstance(item, str)), "路线已规划。")
        self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_missing_origin_pauses_without_queries_then_resumes_saved_destination(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("first"),
                                         route_call("second", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="乘坐地铁2号线。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "上海去虹桥火车站"))[0]
            self.assertIsInstance(paused, InputRequired)
            self.assertEqual(paused.fields, ["origin"])
            self.assertEqual(fixture.calls, [])
            result = await run(graph, "我从人民广场出发", paused.resume_token)
            self.assertEqual("".join(item for item in result if isinstance(item, str)), "乘坐地铁2号线。")
            self.assertEqual(len(graph.pending.entries), 0)
            self.assertEqual(len(graph.checkpointer.storage), 0)
        request = next(call for call in fixture.calls if call.url.path == "/v1/transit/plan")
        self.assertEqual(request.url.params["dest_name"], "虹桥火车站")

    async def test_both_endpoints_can_be_supplied_over_two_resumes_and_tokens_rotate(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("one", [text_field("origin"), text_field("destination")]), ask_call("two", [text_field("destination")]),
                                         route_call("three", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="路线已规划。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            first = (await run(graph, "在上海帮我规划路线"))[0]
            self.assertEqual(first.fields, ["origin", "destination"])
            second = (await run(graph, "人民广场出发", first.resume_token))[0]
            self.assertEqual(second.fields, ["destination"])
            self.assertNotEqual(first.resume_token, second.resume_token)
            self.assertEqual(fixture.calls, [])
            with self.assertRaises(ChatError) as old:
                await run(graph, "重复回复", first.resume_token)
            self.assertEqual(old.exception.code, "HITL_EXPIRED")
            self.assertEqual("".join(item for item in await run(graph, "到虹桥火车站", second.resume_token) if isinstance(item, str)), "路线已规划。")

    async def test_cancel_deletes_checkpoint_and_never_calls_provider(self):
        fixture = RoutingFixture()
        async with fixture.client() as client:
            graph = ChatGraph(PlanningModel(responses=[ask_call("cancel")]),
                              create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "规划路线"))[0]
            self.assertIn("已取消", "".join(await run(graph, "取消", paused.resume_token)))
            self.assertEqual(fixture.calls, [])
            self.assertEqual(graph.pending.entries, {})
            self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_expired_pause_drops_checkpoint(self):
        fixture = RoutingFixture()
        async with fixture.client() as client:
            graph = ChatGraph(PlanningModel(responses=[ask_call("expires")]),
                              create_tools(ChelaileProvider(client)),
                              Settings(_env_file=None, human_input_ttl_seconds=0.01))
            paused = (await run(graph, "规划路线"))[0]
            await asyncio.sleep(0.02)
            with self.assertRaises(ChatError) as expired:
                await run(graph, "人民广场", paused.resume_token)
            self.assertEqual(expired.exception.code, "HITL_EXPIRED")
            self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_ambiguous_place_resumes_with_user_selected_address(self):
        fixture = RoutingFixture()
        fixture.start.append({**fixture.start[0], "address": "另一个区", "lat": 31.5})
        model = PlanningModel(responses=[
            route_call("ambiguous", city="上海", origin="人民广场", destination="虹桥火车站"),
            ask_call("choose", [text_field("origin")], question="请确认黄浦区人民大道185号的人民广场？"),
            route_call("selected", city="上海", origin="人民广场", destination="虹桥火车站", origin_address="黄浦区人民大道185号"), AIMessage(content="路线已规划。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "上海人民广场去虹桥火车站"))[0]
            self.assertEqual(paused.fields, ["origin"])
            self.assertIn("黄浦区人民大道185号", paused.question)
            searches = sum(call.url.path == "/v1/search" for call in fixture.calls)
            await run(graph, "选第一个", paused.resume_token)
            self.assertEqual(sum(call.url.path == "/v1/search" for call in fixture.calls), searches + 2)
            self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_resume_cannot_bypass_saved_history_budget_with_empty_client_history(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("limited"), ask_call("still-missing", [text_field("destination")])])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)),
                              Settings(_env_file=None, max_history_messages=2))
            first = (await run(graph, "规划路线"))[0]
            second = (await run(graph, "人民广场", first.resume_token))[0]
            with self.assertRaises(ChatError) as limit:
                await run(graph, "虹桥火车站", second.resume_token)
            self.assertEqual(limit.exception.code, "CONTEXT_LIMIT")
            self.assertEqual(len(graph.checkpointer.storage), 0)
            self.assertEqual(fixture.calls, [])


class PendingInputTests(unittest.TestCase):
    def test_capacity_expiration_and_single_use(self):
        now = [0]
        deleted = []
        store = PendingInputs(1, 10, deleted.append, clock=lambda: now[0])
        first = store.issue("first")
        with self.assertRaises(ChatError) as full:
            store.issue("second")
        self.assertEqual(full.exception.code, "HITL_CAPACITY")
        self.assertEqual(store.claim(first), "first")
        with self.assertRaises(ChatError):
            store.claim(first)
        token = store.issue("second")
        now[0] = 11
        with self.assertRaises(ChatError):
            store.claim(token)
        self.assertEqual(deleted, ["second"])


class HumanApiTests(unittest.TestCase):
    def test_pause_event_ends_connection_and_releases_slot(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("api")])
        # This scenario stops at interrupt, so no HTTP provider operation is needed.
        import httpx
        provider_client = httpx.AsyncClient(base_url="http://transit", transport=httpx.MockTransport(fixture.handler))
        graph = ChatGraph(model, create_tools(ChelaileProvider(provider_client)), Settings(_env_file=None))
        app = create_app(Settings(_env_file=None, agent_api_token="secret", max_concurrent_requests=1, web_search_enabled=False), graph)
        with TestClient(app) as client:
            headers = {"Authorization": "Bearer secret"}
            response = client.post("/internal/v1/chat/stream", headers=headers, json={"messages": [], "message": "上海去虹桥火车站"})
            frames = [frame for frame in response.text.split("\n\n") if frame.startswith("event: input_required")]
            self.assertEqual(len(frames), 1)
            data = json.loads(frames[0].split("data: ", 1)[1])
            self.assertEqual(data["fields"], ["origin"])
            self.assertEqual(response.text.count("event: done"), 1)
            cancelled = client.post("/internal/v1/chat/stream", headers=headers,
                                    json={"messages": [], "message": "取消", "resume_token": data["resume_token"]})
            self.assertEqual(cancelled.status_code, 200)
            self.assertIn("已取消", cancelled.text)
            replay = client.post("/internal/v1/chat/stream", headers=headers,
                                 json={"messages": [], "message": "人民广场", "resume_token": data["resume_token"]})
            self.assertIn("HITL_EXPIRED", replay.text)
            self.assertNotIn("event: done", replay.text)
        asyncio.run(provider_client.aclose())
