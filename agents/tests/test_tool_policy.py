import asyncio
import unittest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.graph import ChatGraph
from luxiango_agents.main import create_app
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.providers.tencent import TencentMapProvider
from luxiango_agents.providers.transit import TransitPlanner
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.stage_agents import StageAgent
from luxiango_agents.tool_policy import TOOL_NAMES, ToolPolicy, executing_policy
from luxiango_agents.tools import create_tools
from luxiango_agents.usage import RequestUsage, current_usage
from test_chat import FakeGraph
from test_human import ask_call, route_call, text_field
from test_routing import PlanningModel, RoutingFixture
from test_tencent import MapFixture


def policy(prefer_map=False, disabled=(), fallback=True):
    tools = [{"name": name, "enabled": name not in disabled, "priority": (index + 1) * 10, "prompt": ""}
             for index, name in enumerate(TOOL_NAMES)]
    if prefer_map:
        tools[0]["priority"], tools[1]["priority"] = 20, 10
    return {"tools": tools, "planning_prompt": "", "map_fallback_enabled": fallback}


class PolicyValidationTests(unittest.TestCase):
    def test_required_tools_dependencies_and_unknown_names_are_rejected(self):
        for config in [policy(disabled={"request_human_input"}), policy(disabled={"list_cities"})]:
            with self.assertRaises(ValidationError): ToolPolicy.model_validate(config)
        for field, value in [("name", "unregistered_tool"), ("priority", True), ("priority", 0), ("priority", 20)]:
            config = policy(); config["tools"][0][field] = value
            with self.assertRaises(ValidationError): ToolPolicy.model_validate(config)

    def test_explicit_map_request_overrides_default_priority_and_disabled_preference_is_not_replaced(self):
        messages = [HumanMessage(content='使用腾讯地图工具规划上海人民广场到虹桥火车站')]
        self.assertEqual(ToolPolicy.model_validate(policy()).route_tool(TOOL_NAMES, messages), 'plan_map_route')
        messages.append(HumanMessage(content='确认地址'))
        self.assertEqual(ToolPolicy.model_validate(policy()).route_tool(TOOL_NAMES, messages), 'plan_map_route')
        self.assertIsNone(ToolPolicy.model_validate(policy(disabled={'plan_map_route'})).route_tool(TOOL_NAMES, messages))
        self.assertEqual(ToolPolicy.model_validate(policy(prefer_map=True)).route_tool(TOOL_NAMES,
            [HumanMessage(content='不要用腾讯地图规划')]), 'plan_transit_route')
        self.assertFalse(ToolPolicy.model_validate(policy()).for_execution(
            [HumanMessage(content='不要用腾讯地图规划')]).map_fallback_enabled)

    def test_catalog_requires_internal_auth_and_exposes_availability_without_keys(self):
        settings = Settings(_env_file=None, agent_api_token='test-secret')
        with TestClient(create_app(settings, FakeGraph())) as client:
            self.assertEqual(client.get('/internal/v1/tools').status_code, 401)
            response = client.get('/internal/v1/tools', headers={'Authorization': 'Bearer test-secret'})
            self.assertEqual(response.status_code, 200)
            catalog = response.json()
            self.assertEqual({tool['name'] for tool in catalog['tools']}, set(TOOL_NAMES))
            self.assertFalse(next(tool['available'] for tool in catalog['tools'] if tool['name'] == 'plan_map_route'))
            self.assertNotIn('test-secret', response.text)


class PolicyExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def route(self, config, message='上海人民广场到虹桥火车站'):
        traffic, maps = RoutingFixture(), MapFixture()
        model = PlanningModel(responses=[route_call('route', city='上海', origin='人民广场', destination='虹桥火车站'), AIMessage(content='乘坐地铁2号线。')])
        usage = RequestUsage(); token = current_usage.set(usage)
        try:
            async with traffic.client() as client, maps.client() as map_client:
                graph = ChatGraph(model, create_tools(ChelaileProvider(client), TencentMapProvider(map_client, 'fixture')), Settings(_env_file=None))
                output = [item async for item in graph.stream(ChatRequest(messages=[], message=message, tool_policy=config))]
        finally:
            current_usage.reset(token)
        return traffic, maps, usage.snapshot(), output

    async def test_map_priority_is_enforced_and_usage_counts_the_actual_tool(self):
        traffic, maps, usage, _ = await self.route(policy(prefer_map=True))
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(maps.calls), 3)
        self.assertEqual(usage['tool_counts'], {'plan_map_route': 1})
        self.assertEqual(usage['tencent_api_calls'], 3)

    async def test_explicit_map_request_is_executed_even_when_model_picks_primary(self):
        traffic, maps, usage, _ = await self.route(policy(), '使用腾讯地图工具规划上海人民广场到虹桥火车站')
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(maps.calls), 3)
        self.assertEqual(usage['tool_counts'], {'plan_map_route': 1})

    async def test_disabled_map_explicit_request_returns_notice_without_any_provider_call(self):
        traffic, maps, usage, output = await self.route(policy(disabled={'plan_map_route'}), '使用腾讯地图工具规划上海人民广场到虹桥火车站')
        self.assertEqual(traffic.calls, []); self.assertEqual(maps.calls, [])
        self.assertEqual(usage['tool_calls'], 0)
        self.assertIn('未启用或尚未配置', ''.join(item for item in output if isinstance(item, str)))

    async def test_disabled_model_call_is_blocked_before_execution(self):
        with self.assertRaises(ChatError) as error:
            await self.route(policy(disabled={'plan_transit_route'}))
        self.assertEqual(error.exception.code, 'TOOL_DISABLED')

    async def test_fallback_cannot_bypass_disabled_map_or_fallback_switch(self):
        async def run(config):
            primary, maps = AsyncMock(), AsyncMock()
            primary.plan_route.return_value = {'status': 'no_routes'}
            maps.plan_route.return_value = {'status': 'ok'}
            token = executing_policy.set(ToolPolicy.model_validate(config))
            try:
                await asyncio.sleep(0)  # Concurrent tasks must retain separate policies.
                result = await TransitPlanner(primary, maps).plan_route('上海', '起点', '终点')
                return result, maps.plan_route.await_count
            finally: executing_policy.reset(token)
        blocked, off, allowed = await asyncio.gather(run(policy(disabled={'plan_map_route'})), run(policy(fallback=False)), run(policy()))
        self.assertEqual(blocked, ({'status': 'no_routes'}, 0))
        self.assertEqual(off, ({'status': 'no_routes'}, 0))
        self.assertEqual(allowed[1], 1)

    async def test_prompt_and_tool_binding_are_isolated_between_requests(self):
        class Model:
            def __init__(self): self.bindings = []; self.prompts = []
            def bind_tools(self, tools): self.bindings.append(tools); return self
            async def ainvoke(self, messages): self.prompts.append(messages[0].content); return AIMessage(content='交接')
        model = Model(); tools = create_tools(AsyncMock(), AsyncMock()); agent = StageAgent('plan', model, tools)
        config = policy(prefer_map=True, disabled={'search_transit'})
        config['planning_prompt'] = '按管理员配置规划'
        config['tools'][1]['prompt'] = '自定义地图工具描述'
        await agent.ainvoke([], {}, policy=ToolPolicy.model_validate(config))
        bound = model.bindings[-1]
        self.assertEqual(bound[0].name, 'plan_map_route')
        self.assertEqual(bound[0].description, '自定义地图工具描述')
        self.assertNotIn('search_transit', {tool.name for tool in bound})
        self.assertIn('按管理员配置规划', model.prompts[-1])
        self.assertIn('不得假定用户所在城市', model.prompts[-1])
        self.assertNotEqual(next(tool.description for tool in tools if tool.name == 'plan_map_route'), '自定义地图工具描述')
        await agent.ainvoke([], {})
        self.assertNotIn('按管理员配置规划', model.prompts[-1])

    async def test_resume_uses_new_configuration_with_original_checkpoint(self):
        traffic, maps = RoutingFixture(), MapFixture()
        model = PlanningModel(responses=[ask_call('ask', [text_field('city', '城市')]),
            route_call('route', city='上海', origin='人民广场', destination='虹桥火车站'), AIMessage(content='乘坐地铁2号线。')])
        async with traffic.client() as client, maps.client() as map_client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client), TencentMapProvider(map_client, 'fixture')), Settings(_env_file=None))
            paused = [item async for item in graph.stream(ChatRequest(messages=[], message='规划路线', tool_policy=policy()))]
            [item async for item in graph.stream(ChatRequest(messages=[], message='提交确认', resume_token=paused[0].resume_token,
                human_input={'action': 'submit', 'values': {'city': '上海'}}, tool_policy=policy(prefer_map=True)))]
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(maps.calls), 3)
