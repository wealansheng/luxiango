"""直接在内存中执行联调模型夹具，验证四角色协议，不启动监听服务。"""
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import unittest

import httpx
from langchain_openai import ChatOpenAI

from luxiango_agents.config import Settings
from luxiango_agents.graph import ChatGraph
from luxiango_agents.graph.human import InputRequired
from luxiango_agents.providers.chelaile import ChelaileProvider
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.tools import create_tools
from test_routing import RoutingFixture
from test_web_search import SearchFixture


spec = spec_from_file_location("local_e2e_fixture", Path(__file__).resolve().parents[2] / "scripts" / "e2e.py")
e2e = module_from_spec(spec)
spec.loader.exec_module(e2e)


class MemoryRequest(e2e.ModelFixture):
    def __init__(self, payload):
        self.headers = {"Content-Length": str(len(payload))}
        self.rfile = BytesIO(payload)
        self.wfile = BytesIO()
        self.tool_results = []

    def send_response(self, status, message=None):
        self.status = status

    def send_header(self, *args):
        pass

    def end_headers(self):
        pass


class ModelFixtureTests(unittest.IsolatedAsyncioTestCase):
    async def test_four_roles_with_route_hitl_resume_and_empty_search_use_valid_protocol_without_servers(self):
        for scenario in ("route", "human", "empty_search"):
            with self.subTest(scenario=scenario):
                requests = []
                def handle(request):
                    requests.append(json.loads(request.content))
                    handler = MemoryRequest(request.content)
                    handler.do_POST()
                    return httpx.Response(handler.status, headers={"Content-Type": "text/event-stream"}, content=handler.wfile.getvalue())
                traffic, web = RoutingFixture(), SearchFixture(pages=[])
                async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as model_client, traffic.client() as client:
                    model = ChatOpenAI(model="fixture-model", api_key="fixture-only", base_url="https://fixture.invalid/v1",
                        streaming=True, stream_usage=True, http_async_client=model_client)
                    graph = ChatGraph(model, create_tools(ChelaileProvider(client)), Settings(_env_file=None,
                        web_search_enabled=scenario == "empty_search"), web)
                    message = {"route": "规划上海人民广场到虹桥火车站", "human": "帮我规划路线", "empty_search": "博查兜底无结果"}[scenario]
                    output = [item async for item in graph.stream(ChatRequest(messages=[], message=message))]
                    if scenario == "human":
                        paused = output[0]
                        self.assertIsInstance(paused, InputRequired)
                        self.assertEqual(traffic.calls, [])
                        output = [item async for item in graph.stream(ChatRequest(messages=[], message="确认出行信息",
                            resume_token=paused.resume_token, human_input={"action": "submit", "values": {
                                "origin": "人民广场", "destination": "虹桥火车站", "preference": "recommended", "display_options": []}}))]
                    if scenario == "empty_search":
                        paused = next(item for item in output if isinstance(item, InputRequired))
                        self.assertIn("未找到可核实", paused.question)
                        self.assertEqual(len(web.calls), 2)
                    else:
                        text = "".join(item for item in output if isinstance(item, str))
                        self.assertIn("地铁2号线", text)
                        self.assertIn("034", text)
                        self.assertNotIn("PRIVATE", text)
                        self.assertEqual(sum(request.url.path == "/v1/transit/plan" for request in traffic.calls), 1)
                names = [{tool["function"]["name"] for tool in request.get("tools", [])} for request in requests]
                self.assertEqual(names[0], {"submit_analysis", "request_human_input"})
                self.assertTrue(any("submit_integration" in selected for selected in names))
