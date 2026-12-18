import json
import unittest

from langchain_core.messages import AIMessage, ToolMessage
from pydantic import Field, ValidationError

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired, validate_submission, submission_summary
from luxiango_agents.human_schema import HumanInputRequest
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from test_human import ask_call, route_call, run, text_field
from test_routing import PlanningModel, RoutingFixture


class RecordingModel(PlanningModel):
    prompts: list = Field(default_factory=list)

    async def ainvoke(self, input, config=None, **kwargs):
        self.prompts.append(input)
        return await super().ainvoke(input, config, **kwargs)


class OtherInputTests(unittest.TestCase):
    def pending(self, multi=False):
        return HumanInputRequest.model_validate({"question":"请选择","card":{"title":"确认","fields":[{
            "key":"choice","type":"multi_select" if multi else "single_select","label":"地点","required":True,
            "options":[{"value":str(n),"label":f"候选{n}"} for n in range(4)]}]}}).pending()

    def test_custom_single_is_user_input_not_a_new_option(self):
        pending=self.pending()
        result=validate_submission(pending,{"choice":""},{"choice":"  其他地点  "})
        self.assertEqual(result,{"choice":""})
        self.assertIn("其他：其他地点",submission_summary(pending,result,{"choice":"其他地点"}))
        for values, custom in [({"choice":"0"},{"choice":"新地点"}),({"choice":""},{"choice":" "}),
                               ({"choice":""},{"unknown":"x"}),({"choice":""},{"choice":"x"*161})]:
            with self.assertRaises(ChatError): validate_submission(pending,values,custom)

    def test_multi_custom_counts_toward_limit_and_preserves_normal_options(self):
        pending=self.pending(True)
        self.assertEqual(validate_submission(pending,{"choice":["0"]},{"choice":"新地点"}),{"choice":["0"]})
        self.assertIn("候选0、其他：新地点",submission_summary(pending,{"choice":["0"]},{"choice":"新地点"}))
        with self.assertRaises(ChatError): validate_submission(pending,{"choice":["0","1","2","3"]},{"choice":"新地点"})

    def test_custom_cannot_fill_a_hidden_or_text_field(self):
        pending=HumanInputRequest.model_validate({"question":"请选择","card":{"title":"确认","fields":[
            {"key":"mode","type":"single_select","label":"方式","options":[{"value":"a","label":"A"},{"value":"b","label":"B"}]},
            {"key":"hidden","type":"single_select","label":"隐藏","options":[{"value":"x","label":"X"}],"visible_when":{"field":"mode","value":"b"}},
            text_field("city") ]}}).pending()
        for custom in ({"hidden":"绕过"},{"city":"上海"}):
            with self.assertRaises(ChatError): validate_submission(pending,{"mode":"a","city":"上海"},custom)


class OtherInputRoundtripTests(unittest.IsolatedAsyncioTestCase):
    async def test_other_text_survives_resume_separately_from_real_candidates(self):
        fields=[{"key":"meeting","type":"single_select","label":"集合地点","required":True,
                 "options":[{"value":"verified_0","label":"真实候选"}]}]
        model=RecordingModel(responses=[ask_call("other",fields),AIMessage(content="已确认地点"),AIMessage(content="已收到其他集合地点。")])
        fixture=RoutingFixture()
        async with fixture.client() as client:
            graph=ChatGraph(model,create_tools(ChelaileProvider(client)),Settings(_env_file=None))
            paused=(await run(graph,"确认集合地点"))[0]
            with self.assertRaises(ChatError):
                _=[value async for value in graph.stream(ChatRequest(messages=[],message="确认",resume_token=paused.resume_token,
                    human_input={"action":"submit","values":{"meeting":"verified_0"},"custom_values":{"meeting":"新的地点"}}))]
            self.assertIn(paused.resume_token,graph.pending.entries)
            output=[value async for value in graph.stream(ChatRequest(messages=[],message="确认",resume_token=paused.resume_token,
                human_input={"action":"submit","values":{"meeting":""},"custom_values":{"meeting":" 新的地点 "}}))]
        self.assertIn("其他集合地点","".join(output))
        payload=next(json.loads(message.content) for message in model.prompts[1] if isinstance(message,ToolMessage))
        self.assertEqual(payload["values"],{"meeting":""})
        self.assertEqual(payload["custom_values"],{"meeting":"新的地点"})
        self.assertIn("其他：新的地点",payload["text"])


def custom_fields():
    return [text_field("budget_1", "预算"),
            {"key": "pace", "label": "游玩节奏", "type": "single_select", "options": [
                {"value": "relaxed", "label": "轻松"}, {"value": "full", "label": "紧凑"}]},
            {"key": "interests", "label": "兴趣", "type": "multi_select", "required": False, "options": [
                {"value": "history", "label": "历史"}, {"value": "food", "label": "美食"}]}]


class CardTests(unittest.IsolatedAsyncioTestCase):
    async def test_uncertainty_discovered_in_answer_enters_hitl_and_resumes_without_leaking_a_draft(self):
        fixture = RoutingFixture()
        decision = ask_call("final_clarification", [text_field("departure_time", "出发时间")], question="请确认出发时间。")
        decision.content = "不能直接发送给用户的待确认草稿"
        model = RecordingModel(responses=[AIMessage(content="准备组织回答"), decision,
            AIMessage(content="用户已经确认时间"), AIMessage(content="已按确认的时间继续。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            output = await run(graph, "帮我安排出行")
            self.assertEqual(len(output), 1)
            self.assertIsInstance(output[0], InputRequired)
            self.assertEqual(output[0].fields, ["departure_time"])
            self.assertNotIn("草稿", output[0].question)
            resumed = [value async for value in graph.stream(ChatRequest(messages=[], message="提交时间", resume_token=output[0].resume_token,
                human_input={"action": "submit", "values": {"departure_time": "明天上午"}}))]
        self.assertEqual("".join(resumed), "已按确认的时间继续。")
        self.assertEqual(fixture.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_answer_can_ask_after_real_tool_results_and_bad_card_is_repaired(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[route_call("route", city="上海", origin="人民广场", destination="虹桥火车站"),
            ask_call("bad", [text_field("constructor")]),
            ask_call("repair", [text_field("meeting_point", "集合地点")], question="请确认具体集合地点。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            output = await run(graph, "规划路线")
        self.assertIsInstance(output[0], InputRequired)
        self.assertEqual(output[0].fields, ["meeting_point"])
        self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_custom_fields_resume_as_typed_values_and_agent_replans(self):
        fixture = RoutingFixture()
        model = RecordingModel(responses=[ask_call("custom", custom_fields(), question="请确认预算与游玩节奏"),
            AIMessage(content="已有信息足够，可以给攻略。"), AIMessage(content="按预算给出轻松游玩建议。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "帮我安排出游"))[0]
            self.assertEqual(paused.fields, ["budget_1", "pace", "interests"])
            self.assertEqual([field["type"] for field in paused.card["fields"]], ["text", "single_select", "multi_select"])
            values = {"budget_1": "200", "pace": "relaxed", "interests": ["history", "food"]}
            output = [value async for value in graph.stream(ChatRequest(messages=[], message="提交", resume_token=paused.resume_token,
                human_input={"action": "submit", "values": values}))]
        self.assertIn("轻松", "".join(output))
        submitted = next(json.loads(message.content) for message in model.prompts[1] if isinstance(message, ToolMessage))
        self.assertEqual(submitted["values"], values)
        self.assertEqual(submitted["status"], "submitted")
        self.assertEqual(submitted["fields"][1]["options"][0]["label"], "轻松")
        self.assertEqual(fixture.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_invalid_values_preserve_pause_and_can_be_corrected(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("validate", custom_fields()), AIMessage(content="够了"), AIMessage(content="完成。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "安排出游"))[0]
            for values in [{}, {"budget_1": "200", "pace": "invented"},
                           {"budget_1": "200", "pace": "relaxed", "interests": ["food", "food"]}, {"model_api_key": "not-allowed"}]:
                with self.assertRaises(ChatError) as invalid:
                    _ = [value async for value in graph.stream(ChatRequest(messages=[], message="提交", resume_token=paused.resume_token,
                        human_input={"action": "submit", "values": values}))]
                self.assertEqual(invalid.exception.code, "HITL_VALIDATION")
                self.assertIn(paused.resume_token, graph.pending.entries)
            result = [value async for value in graph.stream(ChatRequest(messages=[], message="提交", resume_token=paused.resume_token,
                human_input={"action": "submit", "values": {"budget_1": "200", "pace": "relaxed", "interests": []}}))]
            self.assertEqual("".join(result), "完成。")

    async def test_cancel_does_not_reinvoke_agent_or_provider(self):
        fixture = RoutingFixture()
        model = RecordingModel(responses=[ask_call("cancel", custom_fields())])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "安排出游"))[0]
            output = [value async for value in graph.stream(ChatRequest(messages=[], message="取消", resume_token=paused.resume_token,
                human_input={"action": "cancel", "values": {}}))]
        self.assertIn("已取消", "".join(output))
        self.assertEqual(len(model.prompts), 1)
        self.assertEqual(fixture.calls, [])
        self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_information_enough_has_no_implicit_card_or_extra_preferences(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[route_call("complete", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="完成路线。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            result = await run(graph, "规划路线")
        self.assertFalse(any(isinstance(item, InputRequired) for item in result))
        self.assertEqual("".join(item for item in result if isinstance(item, str)), "完成路线。")

    async def test_bad_tool_arguments_return_to_agent_instead_of_creating_fixed_card(self):
        fixture = RoutingFixture()
        model = RecordingModel(responses=[route_call("bad", city="上海"),
            route_call("fixed", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="已按历史补齐。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            result = await run(graph, "根据之前信息继续")
        self.assertFalse(any(isinstance(item, InputRequired) for item in result))
        self.assertIn("invalid_arguments", str(model.prompts[1]))
        self.assertEqual(sum(call.url.path == "/v1/transit/plan" for call in fixture.calls), 1)

    async def test_mixed_batch_pauses_before_any_business_side_effect(self):
        fixture = RoutingFixture()
        call = ask_call("ask", [text_field("meeting_place", "集合地点")])
        call.tool_calls.extend(route_call("not-yet", city="上海", origin="人民广场", destination="虹桥火车站").tool_calls)
        async with fixture.client() as client:
            graph = ChatGraph(PlanningModel(responses=[call]), create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            result = await run(graph, "先确认集合地点")
        self.assertEqual(result[0].fields, ["meeting_place"])
        self.assertEqual(fixture.calls, [])

    async def test_malformed_card_is_repaired_by_agent_without_template_fallback(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("bad", [text_field("constructor")]),
            ask_call("repaired", [text_field("trip_days", "出行天数")])])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1))
            output = await run(graph, "确认信息")
        self.assertEqual(output[0].fields, ["trip_days"])
        self.assertEqual(fixture.calls, [])

    async def test_repeated_bad_cards_hit_planning_guard_without_running_business_tools(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[ask_call("invalid_1", [text_field("constructor")]), ask_call("invalid_2", [text_field("constructor")])])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None, max_tool_calls=1, max_planning_steps=2))
            with self.assertRaises(ChatError) as limit:
                await run(graph, "确认信息")
            self.assertEqual(limit.exception.code, "PLANNING_LIMIT")
            self.assertEqual(len(graph.checkpointer.storage), 0)
        self.assertEqual(fixture.calls, [])

    def test_conditions_defaults_and_controls_checked_without_business_field_whitelist(self):
        fields = [{"key": "transport", "type": "single_select", "label": "交通方式", "options": [
            {"value": "bus", "label": "公交"}, {"value": "other", "label": "其他"}]},
            text_field("transport_note", "补充说明", visible_when={"field": "transport", "value": "other"})]
        pending = HumanInputRequest.model_validate({"question": "选择方式", "card": {"title": "出行方式", "fields": fields}}).pending()
        for values in [{"transport": "other"}, {"transport": "bus", "transport_note": "hidden"}]:
            with self.assertRaises(ChatError): validate_submission(pending, values)
        self.assertEqual(validate_submission(pending, {"transport": "other", "transport_note": " 步行 "})["transport_note"], "步行")
        for invalid in [[text_field("constructor")], [text_field("budget"), text_field("budget")],
                        [{**text_field("budget"), "type": "iframe"}], list(reversed(fields))]:
            with self.assertRaises(ValidationError):
                HumanInputRequest.model_validate({"question": "确认", "card": {"title": "确认", "fields": invalid}})

    def test_submission_still_requires_resume_capability(self):
        with self.assertRaises(ValidationError):
            ChatRequest(messages=[], message="提交", human_input={"action": "submit", "values": {}})
