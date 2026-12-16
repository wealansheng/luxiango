"""Tool logs are bounded, structured and emitted for every handled tool decision."""
from contextlib import AsyncExitStack
import unittest

from langchain_core.messages import AIMessage

from luxiango_agents.graph.human import InputRequired
from luxiango_agents.tool_log import ToolLog, MAX_LOG_CHARS, current_tool_log_sink
from test_human import ask_call, route_call, text_field
import test_map_fallback_review as fallback_tests

ROUTE_ARGS = fallback_tests.ROUTE_ARGS


async def collect_tool_logs(helper, graph, **extra):
    logs = []
    token = current_tool_log_sink.set(logs.append)
    try:
        output = await helper.collect(graph, **extra)
    finally:
        current_tool_log_sink.reset(token)
    return output, logs


class ToolLogTests(unittest.IsolatedAsyncioTestCase):
    def test_payload_bounds_large_arguments_and_results(self):
        event = ToolLog("search_transit", {"keyword": "x" * 5000}).event("ok", result={"content": "y" * 5000})
        self.assertEqual(event.name, "tool_log")
        self.assertEqual(event.data["status"], "ok")
        self.assertEqual(len(event.data["args"]), MAX_LOG_CHARS)
        self.assertEqual(len(event.data["result"]), MAX_LOG_CHARS)
        self.assertTrue(event.data["args"].endswith("…"))
        self.assertTrue(event.data["result"].endswith("…"))
        self.assertEqual(event.data["error_code"], "")
        self.assertIsInstance(event.data["duration_ms"], int)

    async def test_graph_emits_one_log_per_tool_decision_for_pause_and_resume(self):
        helper = fallback_tests.MapFallbackReviewTests()
        async with AsyncExitStack() as stack:
            graph, _, _ = await helper.graph(stack, [
                ask_call("ask-origin", [text_field("origin_address")]),
                route_call("confirmed-route", **ROUTE_ARGS),
                AIMessage(content="乘坐地铁2号线。")])
            output, logs = await collect_tool_logs(helper, graph)
            paused = next(item for item in output if isinstance(item, InputRequired))
            self.assertEqual([log["name"] for log in logs], ["request_human_input"])
            self.assertEqual(logs[0]["status"], "ok")
            self.assertIn("origin_address", logs[0]["args"])
            self.assertEqual(logs[0]["result"], '{"status": "waiting_for_user"}')
            _, resumed_logs = await collect_tool_logs(helper, graph, resume_token=paused.resume_token,
                                                      human_input={"action": "submit", "values": {"origin_address": "人民大道185号"}})
        logs = resumed_logs
        self.assertEqual([log["name"] for log in logs], ["plan_transit_route"])
        self.assertEqual(logs[0]["status"], "ok")
        self.assertIn("人民广场", logs[0]["args"])
        self.assertIn("plans", logs[0]["result"])
        self.assertTrue(logs[0]["started_at"])
        self.assertNotIn("fixture-only", str(logs))


if __name__ == "__main__":
    unittest.main()
