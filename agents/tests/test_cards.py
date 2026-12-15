import unittest

from langchain_core.messages import AIMessage
from pydantic import Field, ValidationError

from luxiango_agents.config import Settings
from luxiango_agents.errors import ChatError
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import ambiguous_input, validate_submission
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from test_human import route_call, run
from test_routing import PlanningModel, RoutingFixture


class RecordingModel(PlanningModel):
    prompts: list = Field(default_factory=list)

    async def ainvoke(self, input, config=None, **kwargs):
        self.prompts.append(input)
        return await super().ainvoke(input, config, **kwargs)


class CardTests(unittest.IsolatedAsyncioTestCase):
    async def test_structured_text_radio_and_multi_select_resume_without_another_planner_call(self):
        fixture = RoutingFixture()
        # Only a planning response and an answer: card values must not be reinterpreted by a planning LLM.
        model = RecordingModel(responses=[route_call("card", city="上海"), AIMessage(content="已按少步行规划路线。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "上海帮我规划路线"))[0]
            self.assertEqual({field["type"] for field in paused.card["fields"]}, {"text", "single_select", "multi_select"})
            result = [value async for value in graph.stream(ChatRequest(
                messages=[], message="提交出行信息", resume_token=paused.resume_token,
                human_input={"action": "submit", "values": {"origin": "人民广场", "destination": "虹桥火车站",
                             "preference": "less_walking", "display_options": ["walking", "alternatives"]}}))]
            self.assertIn("少步行", "".join(result))
            request = next(call for call in fixture.calls if call.url.path == "/v1/transit/plan")
            self.assertEqual(request.url.params["strategy"], "2")
            selected_display = model.prompts[-1][-1].content.split("用户希望展示的附加信息：")[1]
            self.assertIn("步行距离、其他方案", selected_display)
            self.assertNotIn("预计耗时", selected_display)
            self.assertEqual(len(graph.checkpointer.storage), 0)

    async def test_invalid_form_does_not_consume_pause_and_can_be_corrected(self):
        fixture = RoutingFixture()
        model = PlanningModel(responses=[route_call("invalid", city="上海", destination="虹桥火车站"), AIMessage(content="完成。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "上海去虹桥火车站"))[0]
            for values in [{}, {"origin": "人民广场", "preference": "invented"},
                           {"origin": "人民广场", "display_options": ["walking", "walking"]},
                           {"origin": "人民广场", "model_api_key": "not-allowed"}]:
                with self.assertRaises(ChatError) as invalid:
                    _ = [value async for value in graph.stream(ChatRequest(messages=[], message="提交", resume_token=paused.resume_token,
                         human_input={"action": "submit", "values": values}))]
                self.assertEqual(invalid.exception.code, "HITL_VALIDATION")
                self.assertIn(paused.resume_token, graph.pending.entries)
                self.assertEqual(fixture.calls, [])
            output = [value async for value in graph.stream(ChatRequest(messages=[], message="提交", resume_token=paused.resume_token,
                      human_input={"action": "submit", "values": {"origin": "人民广场"}}))]
            self.assertEqual("".join(output), "完成。")

    async def test_single_choice_is_resolved_from_saved_candidates(self):
        fixture = RoutingFixture()
        fixture.start.append({**fixture.start[0], "address": "浦东新区另一地址", "lat": 31.5})
        model = PlanningModel(responses=[route_call("choice", city="上海", origin="人民广场", destination="虹桥火车站"), AIMessage(content="完成。")])
        async with fixture.client() as client:
            graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "规划路线"))[0]
            choices = paused.card["fields"][0]
            self.assertEqual(choices["type"], "single_select")
            self.assertEqual(choices["default"], "")
            _ = [value async for value in graph.stream(ChatRequest(messages=[], message="确认候选", resume_token=paused.resume_token,
                 human_input={"action": "submit", "values": {"origin_choice": "choice_1", "preference": "fewer_transfers", "display_options": []}}))]
        request = next(call for call in fixture.calls if call.url.path == "/v1/transit/plan")
        self.assertEqual(request.url.params["origin_lat"], "31.5")
        self.assertEqual(request.url.params["strategy"], "1")

    async def test_cancel_button_cleans_checkpoint_without_model_or_provider_call(self):
        fixture = RoutingFixture()
        async with fixture.client() as client:
            graph = ChatGraph(PlanningModel(responses=[route_call("cancel-card", city="上海")]),
                              create_tools(ChelaileProvider(client)), Settings(_env_file=None))
            paused = (await run(graph, "规划路线"))[0]
            output = [value async for value in graph.stream(ChatRequest(messages=[], message="按钮操作", resume_token=paused.resume_token,
                      human_input={"action": "cancel", "values": {}}))]
            self.assertIn("已取消", "".join(output))
            self.assertEqual(fixture.calls, [])
            self.assertEqual(graph.pending.entries, {})
            self.assertEqual(len(graph.checkpointer.storage), 0)

    def test_custom_choice_requires_text_and_rejects_hidden_values(self):
        pending = ambiguous_input({"field": "origin", "message": "请选择起点", "candidates": [{"name": "人民广场", "address": "黄浦区"}]})
        for values in [{"origin_choice": "custom"}, {"origin_choice": "choice_0", "origin": "hidden change"}]:
            with self.assertRaises(ChatError):
                validate_submission(pending, values)
        result = validate_submission(pending, {"origin_choice": "custom", "origin": " 另一个地点 "})
        self.assertEqual(result["origin"], "另一个地点")

    def test_structured_submission_requires_resume_capability(self):
        with self.assertRaises(ValidationError):
            ChatRequest(messages=[], message="提交", human_input={"action": "submit", "values": {}})


if __name__ == "__main__":
    unittest.main()
