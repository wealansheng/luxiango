"""四 Agent 编排测试：显式脚本覆盖角色交接、权限、修复、HITL 和退回规划。"""
import json
import unittest
from typing import Any
from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from pydantic import Field

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.events import BusinessEvent
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.providers.tencent import TencentMapProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from stage_fixtures import completion, fixed_handoff
from test_human import ask_call, route_call, text_field
from test_routing import RoutingFixture
from test_tencent import MapFixture


class RoleModel(FakeMessagesListChatModel):
    record: Any = Field(exclude=True)

    async def ainvoke(self, input, config=None, **kwargs):
        self.record(input)
        return await super().ainvoke(input, config, **kwargs)


class ScriptedAgents:
    def __init__(self, **scripts):
        self.scripts = {
            "analyze": [completion("submit_analysis"), completion("submit_analysis", goal="按确认后的信息继续")],
            "plan": [AIMessage(content="内部规划交接"), AIMessage(content="内部规划交接")],
            "integrate": [completion("submit_integration"), completion("submit_integration")],
            "answer": [AIMessage(content="已根据确认信息回答。"), AIMessage(content="已根据确认信息回答。")],
            **scripts,
        }
        self.logs = []

    def bind_tools(self, tools, **kwargs):
        if kwargs.get("tool_choice") in {"RouteReplyDecision", "GeneralReplyDecision"}:
            return fixed_handoff(tools)
        names = {item["name"] if isinstance(item, dict) else item.name for item in tools}
        role = ("analyze" if "submit_analysis" in names else "integrate" if "submit_integration" in names
                else "plan" if "plan_transit_route" in names else "answer")
        def record(messages):
            if sum(item[0] == role for item in self.logs) >= len(self.scripts[role]):
                raise AssertionError(f"角色 {role} 出现意外重复调用")
            self.logs.append((role, messages, names))
        return RoleModel(responses=self.scripts[role], record=record)


def handoff(messages):
    return json.loads(next(message.content for message in reversed(messages)
                           if isinstance(message, ToolMessage) and message.name == "agent_handoff"))


async def collect(graph, **kwargs):
    return [item async for item in graph.stream(ChatRequest(messages=[], message="安排出行", **kwargs))]


class FourAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_four_roles_are_real_model_calls_with_isolated_prompts_permissions_and_handoffs(self):
        model = ScriptedAgents(analyze=[completion("submit_analysis", goal="查询上海路线", query_kind="transit")],
            integrate=[completion("submit_integration", answer_outline=["已核对的路线要点"])])
        traffic = RoutingFixture()
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "plan", "integrate", "answer"])
        self.assertEqual("".join(item for item in output if isinstance(item, str)), "已根据确认信息回答。")
        self.assertNotIn("内部", "".join(output))
        titles = {"analyze": "你是分析 Agent", "plan": "你是规划 Agent", "integrate": "你是整合 Agent", "answer": "你是回答 Agent"}
        for role, messages, names in model.logs:
            system = [message.content for message in messages if isinstance(message, SystemMessage)]
            self.assertEqual(len(system), 1)
            self.assertIn(titles[role], system[0])
            for other in titles.keys() - {role}:
                self.assertNotIn(titles[other], system[0])
            self.assertIn("只要拿不准", system[0])
            if role != "plan":
                self.assertFalse(names & {"plan_transit_route", "plan_map_route", "list_cities", "search_transit"})
        self.assertEqual(model.logs[0][2], {"submit_analysis", "request_human_input"})
        self.assertEqual(model.logs[2][2], {"submit_integration", "request_human_input"})
        self.assertEqual(model.logs[3][2], {"request_human_input"})
        self.assertEqual(handoff(model.logs[1][1])["analysis"]["goal"], "查询上海路线")
        self.assertEqual(handoff(model.logs[3][1])["integration"]["answer_outline"], ["已核对的路线要点"])
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_every_role_can_pause_and_resume_through_fresh_analysis_without_leaking_drafts(self):
        for role in ("analyze", "plan", "integrate", "answer"):
            with self.subTest(role=role):
                ask = ask_call(f"{role}-ask", [text_field("meeting_place", "集合地点")])
                ask.content = "不能公开的待确认草稿"
                normal = (completion("submit_analysis", goal="确认后的集合安排") if role == "analyze" else
                          completion("submit_integration") if role == "integrate" else AIMessage(content="已确认。"))
                model = ScriptedAgents(**{role: [ask, normal]})
                traffic = RoutingFixture()
                async with traffic.client() as client:
                    graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_planning_steps=1))
                    paused = await collect(graph)
                    self.assertEqual(len(paused), 1)
                    self.assertIsInstance(paused[0], InputRequired)
                    calls_before = len(model.logs)
                    output = await collect(graph, resume_token=paused[0].resume_token,
                        human_input={"action": "submit", "values": {"meeting_place": "人民广场北门"}})
                self.assertEqual(model.logs[calls_before][0], "analyze")
                values = next(json.loads(message.content)["values"] for message in model.logs[calls_before][1]
                    if isinstance(message, ToolMessage) and '"status": "submitted"' in message.content)
                self.assertEqual(values, {"meeting_place": "人民广场北门"})
                self.assertFalse(any(isinstance(item, InputRequired) for item in output))
                self.assertNotIn("草稿", "".join(output))
                self.assertEqual(traffic.calls, [])
                self.assertEqual(len(graph.pending.entries), 0)

    async def test_integration_can_return_missing_subtask_to_planner_with_facts_and_reason(self):
        traffic = RoutingFixture()
        model = ScriptedAgents(plan=[AIMessage(content="检查已有结果"),
            route_call("route", city="上海", origin="人民广场", destination="虹桥火车站")],
            integrate=[completion("submit_integration", next_action="replan", reason="尚缺实际同城交通路线"),
                completion("submit_integration", facts=[{"kind": "traffic", "text": "人民广场乘地铁2号线至虹桥火车站"}])])
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "plan", "integrate", "plan", "integrate", "answer"])
        self.assertEqual(handoff(model.logs[3][1])["integration"]["reason"], "尚缺实际同城交通路线")
        self.assertIn("plans", str(model.logs[4][1]))
        self.assertIn("地铁2号线", str(handoff(model.logs[-1][1])["integration"]))
        self.assertEqual(sum(request.url.path == "/v1/transit/plan" for request in traffic.calls), 1)
        self.assertEqual("".join(item for item in output if isinstance(item, str)), "已根据确认信息回答。")

    async def test_invalid_analysis_stays_in_analysis_until_structured_handoff_is_valid(self):
        invalid = completion("submit_analysis", query_kind="invented", model_api_key="forbidden")
        model = ScriptedAgents(analyze=[invalid, completion("submit_analysis")])
        traffic = RoutingFixture()
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "analyze", "plan", "integrate", "answer"])
        self.assertIn("阶段交接无效", str(model.logs[1][1][-1]))
        self.assertNotIn("forbidden", str(handoff(model.logs[2][1])))
        self.assertEqual("".join(output), "已根据确认信息回答。")

    async def test_removed_web_facts_are_rejected_and_summary_is_repaired_in_integration(self):
        model = ScriptedAgents(integrate=[
            completion("submit_integration", facts=[{"kind": "web", "text": "网页参考", "source_ids": ["99"]}]),
            completion("submit_integration", facts=[{"kind": "general", "text": "现有查询不包含联网搜索"}])])
        traffic = RoutingFixture()
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "plan", "integrate", "integrate", "answer"])
        self.assertEqual(handoff(model.logs[-1][1])["integration"]["facts"][0]["kind"], "general")
        self.assertEqual(traffic.calls, [])
        self.assertNotIn("99", "".join(item for item in output if isinstance(item, str)))

    async def test_malformed_hitl_card_is_repaired_by_the_agent_that_created_it(self):
        for role in ("analyze", "plan", "integrate", "answer"):
            model = ScriptedAgents(**{role: [ask_call("bad", [text_field("constructor")]),
                ask_call("repaired", [text_field("address", "地址")])]})
            traffic = RoutingFixture()
            async with traffic.client() as client:
                graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
                output = await collect(graph)
            self.assertEqual(output[0].fields, ["address"])
            self.assertEqual([entry[0] for entry in model.logs][-2:], [role, role])
            self.assertEqual(traffic.calls, [])

    async def test_map_fallback_is_handed_to_integration_and_answer_without_a_search_node(self):
        traffic, maps = RoutingFixture(), MapFixture()
        traffic.start = []
        model = ScriptedAgents(plan=[route_call("route", city="上海", origin="人民广场", destination="虹桥火车站")],
            integrate=[completion("submit_integration", facts=[{"kind": "traffic", "text": "地图核验的地铁2号线"}])],
            answer=[AIMessage(content="乘坐地铁2号线，预计30分钟，为查询时刻估算，不保证实时到站。")])
        async with traffic.client() as client, maps.client() as map_client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client), TencentMapProvider(map_client, "fixture")),
                              Settings(_env_file=None))
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "plan", "integrate", "answer"])
        self.assertEqual(len(maps.calls), 3)
        for _, messages, _ in model.logs[2:]:
            verified = handoff(messages)["verified_route"]
            self.assertEqual(verified["primary_reason"], "place_not_found")
            self.assertEqual(verified["plans"][0]["duration_seconds"], 1800)
        self.assertEqual(next(item.data for item in output if isinstance(item, BusinessEvent))["lines"], ["地铁2号线"])
        self.assertNotIn("web_search", graph.graph.get_graph().nodes)
        self.assertEqual(model.logs[1][2], {"list_cities", "search_transit", "plan_transit_route", "plan_map_route", "request_human_input", "nearby_stops", "line_detail", "nearest_bus"})

    async def test_rejected_reply_retries_only_the_answer_role_and_preserves_verified_facts(self):
        traffic = RoutingFixture()
        reviewer = SimpleNamespace(review=AsyncMock(side_effect=[False, True]))
        model = ScriptedAgents(plan=[route_call("route", city="上海", origin="人民广场", destination="虹桥火车站")],
            answer=[AIMessage(content="虚构地铁999号线"), AIMessage(content="乘坐地铁2号线，约30分钟，不保证实时到站。")])
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None), reply_reviewer=reviewer)
            output = await collect(graph)
        self.assertEqual([role for role, *_ in model.logs], ["analyze", "plan", "integrate", "answer", "answer"])
        self.assertEqual(reviewer.review.await_count, 2)
        self.assertEqual(sum(request.url.path == "/v1/transit/plan" for request in traffic.calls), 1)
        self.assertEqual(handoff(model.logs[-1][1])["verified_route"], handoff(model.logs[-2][1])["verified_route"])
        self.assertIn("未通过", str(model.logs[-1][1][-1]))
        self.assertNotIn("999", "".join(item for item in output if isinstance(item, str)))

    async def test_removed_search_call_is_rejected_before_any_external_query(self):
        model = ScriptedAgents(plan=[AIMessage(content="", tool_calls=[{
            "name": "search_travel", "args": {"query": "上海攻略"}, "id": "obsolete-search", "type": "tool_call"}])])
        traffic = RoutingFixture()
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            with self.assertRaises(ChatError) as error:
                await collect(graph)
        self.assertEqual(error.exception.code, "INVALID_TOOL_CALL")
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_stage_repair_budget_prevents_unstructured_loops_and_cleans_checkpoint(self):
        for role in ("analyze", "integrate"):
            model = ScriptedAgents(**{role: [AIMessage(content="不符合结构的内部输出")]})
            traffic = RoutingFixture()
            async with traffic.client() as client:
                graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_planning_steps=1))
                with self.assertRaises(ChatError) as error:
                    await collect(graph)
            self.assertEqual(error.exception.code, "PLANNING_LIMIT")
            self.assertEqual(len(graph.checkpointer.storage), 0)
            self.assertEqual(traffic.calls, [])

    async def test_replanning_loop_is_bounded_separately_from_business_tool_quota(self):
        model = ScriptedAgents(plan=[AIMessage(content="交给整合检查")],
            integrate=[completion("submit_integration", next_action="replan", reason="缺少子任务结果")])
        traffic = RoutingFixture()
        async with traffic.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_planning_steps=1))
            with self.assertRaises(ChatError) as error:
                await collect(graph)
        self.assertEqual(error.exception.code, "PLANNING_LIMIT")
        self.assertEqual(traffic.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)
