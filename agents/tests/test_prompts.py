import unittest
from unittest.mock import AsyncMock

from luxiango_agents.prompts import ANSWER_PROMPT, COMMON_PROMPT, PLANNING_PROMPT
from luxiango_agents.tools import create_tools


class PromptGuardTests(unittest.TestCase):
    def test_route_prompt_forbids_city_assumption_and_prefers_card_choices(self):
        for phrase in ("不得假定用户所在城市", "城市字段使用 text", "让用户输入城市名", "request_human_input",
                       "不要用普通正文提问", "优先使用 single_select", "城市等用户尚未确认的字段不要设置默认值"):
            self.assertIn(phrase, COMMON_PROMPT + PLANNING_PROMPT)
        self.assertIn("不要在最终回复中用正文追问", ANSWER_PROMPT)

    def test_tools_require_hitl_for_missing_city_and_prefer_selection_cards(self):
        tools = {tool.name: tool for tool in create_tools(AsyncMock(), AsyncMock())}
        self.assertIn("禁止假定城市、起终点或默认城市", tools["plan_transit_route"].description)
        self.assertIn("HITL 卡片的 text 输入框", tools["plan_transit_route"].description)
        self.assertIn("禁止假定城市", tools["plan_map_route"].description)
        self.assertIn("禁止假定城市", tools["search_transit"].description)
        self.assertIn("城市字段使用 text", tools["request_human_input"].description)
        self.assertIn("不能用普通文本追问", tools["request_human_input"].description)


if __name__ == "__main__":
    unittest.main()
