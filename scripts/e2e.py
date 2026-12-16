"""Run the real Java + LangGraph + Chelaile stack with a local model fixture.

No paid model requests or production credentials are used. Pass --live-transit
to additionally exercise the external Chelaile search and route-planning upstream.
"""
import argparse
from uuid import uuid4
from infra import isolated_storage, usage_snapshot
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer

import httpx

ROOT = Path(__file__).resolve().parents[1]


def port():
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


def java_executable():
    # Oracle's Windows PATH shim can spawn a detached JVM; launch the real JDK
    # executable so Popen owns the process and termination releases its JAR.
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    info = subprocess.run([shutil.which("java"), "-XshowSettings:properties", "-version"],
                          capture_output=True, text=True, creationflags=flags, check=True)
    home = re.search(r"^\s*java\.home\s*=\s*(.+)$", info.stderr, re.MULTILINE)
    if not home:
        raise RuntimeError("Cannot resolve java.home")
    return str(Path(home.group(1).strip()) / "bin" / ("java.exe" if os.name == "nt" else "java"))


class ModelFixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    tool_results = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = request["messages"]
        user = next(message["content"] for message in reversed(messages) if message["role"] == "user")
        wants_human = any(message["role"] == "user" and (message["content"].startswith("人机确认：")
                          or "帮我规划路线" in message["content"]) for message in messages)
        wants_route = user.startswith("规划上海") or wants_human
        handoff_ids = {call["id"] for message in messages for call in message.get("tool_calls", [])
                       if call["function"]["name"] == "agent_handoff"}
        results = [json.loads(message["content"]) for message in messages
                   if message["role"] == "tool" and message["tool_call_id"] not in handoff_ids]
        self.tool_results.extend(results)
        if user == "model-error":
            body = json.dumps({"error": {"message": "fixture unavailable", "type": "server_error"}}).encode()
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()

        def delta(value, finish=None):
            data = {"id": "chatcmpl-local", "object": "chat.completion.chunk", "created": 1,
                    "model": "fixture-model", "choices": [{"index": 0, "delta": value, "finish_reason": finish}]}
            self.wfile.write(("data: " + json.dumps(data, ensure_ascii=False) + "\n\n").encode())
            self.wfile.flush()

        names = {item["function"]["name"] for item in request.get("tools", [])}
        # 协议夹具显式识别四种角色，不将分析/整合的交接工具误认为业务查询。
        completed = next((name for name in ("submit_analysis", "submit_integration") if name in names), None)
        if completed:
            if completed == "submit_analysis":
                args = {"goal": user, "tasks": [user], "confirmed_context": [],
                        "query_kind": "web" if wants_web else "transit"}
            else:
                args = {"facts": [], "answer_outline": ["基于工具记录回复"], "limitations": [], "next_action": "answer", "reason": ""}
            selected = completed
            if completed == "submit_integration" and wants_web and "无结果" in user:
                selected = "request_human_input"
                args = {"question": "未找到可核实的信息，请补充更具体的目的地。", "card": {
                    "title": "确认查询信息", "fields": [{"key": "destination_hint", "type": "text", "label": "具体目的地",
                    "required": True, "default": "", "max_length": 100}]}}
            delta({"role": "assistant", "tool_calls": [{"index": 0, "id": f"{selected}-fixture", "type": "function",
                "function": {"name": selected, "arguments": json.dumps(args, ensure_ascii=False)}}]})
            delta({}, "tool_calls")
        elif "plan_transit_route" in names:
            call = None
            choice = request.get("tool_choice", {})
            choice_name = choice.get("function", {}).get("name") if isinstance(choice, dict) else ""
            if choice_name in {"RouteReplyDecision", "GeneralReplyDecision"}:
                verdict = ({"approved": True, "route_matches": True, "request_matches": True,
                            "no_unsupported_claims": True, "reason": "fixture approval"}
                           if choice_name == "RouteReplyDecision" else
                           {"approved": True, "requires_route_evidence": False, "reason": "fixture approval"})
                call = {"name": choice_name, "arguments": json.dumps(verdict)}
            elif wants_human:
                # 夹具模拟 Agent 的结构化决策；业务代码不再依据缺失字段自动生成卡片。
                user_texts = " ".join(message["content"] for message in messages if message["role"] == "user")
                missing = [key for key, name in (("origin", "人民广场"), ("destination", "虹桥火车站")) if name not in user_texts]
                if missing:
                    fields = [{"key": key, "type": "text", "label": "起点" if key == "origin" else "终点",
                               "required": True, "max_length": 100, "default": ""} for key in missing]
                    if len(missing) == 2:
                        fields.extend([
                            {"key": "preference", "type": "single_select", "label": "偏好", "required": True, "default": "recommended",
                             "options": [{"value": "recommended", "label": "推荐"}, {"value": "less_walking", "label": "少步行"}]},
                            {"key": "display_options", "type": "multi_select", "label": "展示信息", "required": False, "default": [],
                             "options": [{"value": "duration", "label": "耗时"}, {"value": "walking", "label": "步行"}]}])
                    call = {"name": "request_human_input", "arguments": json.dumps({"question": "请补充出行信息", "card": {
                        "title": "确认出行信息", "fields": fields, "submit_label": "继续规划", "cancel_label": "取消"}}, ensure_ascii=False)}
                else:
                    submitted = next((result["values"] for result in reversed(results) if result.get("status") == "submitted"), {})
                    call = {"name": "plan_transit_route", "arguments": json.dumps({"city": "上海", "origin": "人民广场",
                        "destination": "虹桥火车站", "preference": submitted.get("preference", "recommended")}, ensure_ascii=False)}
            elif not results and wants_route:
                call = {"name": "plan_transit_route", "arguments": json.dumps({"city": "上海", "origin": "人民广场",
                        "destination": "虹桥火车站", "preference": "less_walking"}, ensure_ascii=False)}
            elif not results:
                call = {"name": "list_cities", "arguments": json.dumps({"name": "上海"}, ensure_ascii=False)}
            elif "71" in user and not any("lines" in result for result in results):
                city = results[0]["cities"][0]["cityId"]
                call = {"name": "search_transit", "arguments": json.dumps({"city_id": city, "keyword": "71"})}
            if call:
                delta({"role": "assistant", "tool_calls": [{"index": 0, "id": f"call_{len(results)}",
                       "type": "function", "function": call}]})
                delta({}, "tool_calls")
            else:
                delta({"role": "assistant", "content": "PRIVATE PLANNING"})
                delta({}, "stop")
        else:
            if wants_route:
                route = next(result for result in reversed(results) if "plans" in result)
                if route["status"] == "ok":
                    first = route["plans"][0]
                    ride = next(segment for segment in first["segments"] if segment["type"] in ("bus", "metro"))
                    text = (f"{route['city']}，城市 ID {route['city_id']}：乘坐{ride['name']}，"
                            f"从{ride['departure_stop']}到{ride['arrival_stop']}。"
                            f"预计约{round(first['duration_seconds'] / 60)}分钟，"
                            f"步行约{round(first['walking_distance_meters'])}米。")
                else:
                    text = route["message"]
            else:
                city = results[0]["cities"][0]
                text = f"查询到{city['cityName']}，城市 ID 为 {city['cityId']}。"
                search = next((result for result in results if "lines" in result), None)
                if search is not None:
                    text += f"查到 {len(search['lines'])} 条线路候选。"
            for index in range(0, len(text), 3):
                delta({"role": "assistant", "content": text[index:index + 3]})
                time.sleep(0.01)
            delta({}, "stop")
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


def wait_ready(url, process, headers=None):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Service exited before ready: {url}")
        try:
            if httpx.get(url, headers=headers, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise TimeoutError(f"Service not ready: {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-transit", action="store_true")
    parser.add_argument("--serve-ui", type=int, metavar="PORT", help="Keep the fixture stack and a local built-H5 preview running for UI checks")
    args = parser.parse_args()
    storage_context = isolated_storage()
    storage = storage_context.__enter__()
    client = None
    transit_port, agent_port, backend_port = port(), port(), port()
    model = ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    processes = []
    logs = []
    token = "local-e2e-only"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    (ROOT / ".cache").mkdir(exist_ok=True)
    temporary = tempfile.TemporaryDirectory(prefix="luxiango-e2e-", dir=ROOT / ".cache")
    preview = None
    try:
        # Cleanup happens after all child processes and log handles are closed on Windows.
        with nullcontext(temporary.name) as directory:
            def start(name, command, cwd, extra):
                log = open(Path(directory) / f"{name}.log", "w+", encoding="utf-8")
                logs.append((name, log))
                process = subprocess.Popen(command, cwd=cwd, env={**os.environ, **extra}, stdout=log,
                                           stderr=subprocess.STDOUT, creationflags=flags)
                processes.append(process)
                return process

            transit = start("transit", [shutil.which("node"), "dist/api/server.js"], ROOT / "chelaile-api-server",
                            {"PORT": str(transit_port), "HOST": "127.0.0.1", "API_KEY": "", "DATA_BASE_URL": "",
                             "DATA_DIR": str(ROOT / "chelaile-api-server/data"), "LOG_REQUESTS": "false"})
            wait_ready(f"http://127.0.0.1:{transit_port}/v1/health", transit)
            agent = start("agent", [sys.executable, "-m", "uvicorn", "luxiango_agents.main:app", "--host", "127.0.0.1",
                                    "--port", str(agent_port)], ROOT / "agents",
                          {**storage, "AGENT_API_TOKEN": token, "MODEL_API_KEY": "local-fixture-not-a-real-key",
                           "MODEL_BASE_URL": f"http://127.0.0.1:{model.server_port}/v1", "MODEL_NAME": "fixture-model",
                           "CHELAILE_BASE_URL": f"http://127.0.0.1:{transit_port}", "CHELAILE_API_KEY": "",
                           "LANGSMITH_TRACING": "false", "TENCENT_MAP_ENABLED": "false"})
            wait_ready(f"http://127.0.0.1:{agent_port}/health/ready", agent)
            backend = start("backend", [java_executable(), f"-Djava.io.tmpdir={directory}", "-jar", "target/luxiango-backend-0.1.0.jar"], ROOT / "backend",
                            {**storage, "WECHAT_APP_ID": "", "WECHAT_APP_SECRET": "", "SERVER_PORT": str(backend_port), "AGENT_API_TOKEN": token,
                             "AGENT_BASE_URL": f"http://127.0.0.1:{agent_port}"})
            wait_ready(f"http://127.0.0.1:{backend_port}/health/ready", backend)
            url = f"http://127.0.0.1:{backend_port}/api/v1/chat/stream"
            client = httpx.Client(timeout=45)
            base = f"http://127.0.0.1:{backend_port}"
            csrf = client.get(base + "/api/v1/auth/csrf").json()["csrf_token"]
            client.headers["X-CSRF-Token"] = csrf
            registered = client.post(base + "/api/v1/auth/register", json={"username": "e2e" + uuid4().hex[:20], "password": uuid4().hex})
            assert registered.status_code == 200, registered.text
            client.headers["X-CSRF-Token"] = registered.json()["csrf_token"]
            resumed_conversations = {}

            def prepare(payload):
                payload = dict(payload)
                capability = payload.get("resume_token")
                conversation = resumed_conversations.get(capability)
                if not conversation:
                    created = client.post(base + "/api/v1/conversations", json={"title": "集成验收"})
                    assert created.status_code == 200, created.text
                    conversation = created.json()["id"]
                return {**payload, "conversation_id": conversation, "client_message_id": str(uuid4()), "client_request_id": str(uuid4())}

            def chat_post(json, timeout=45):
                payload = prepare(json)
                response = client.post(url, json=payload, timeout=timeout)
                for frame in response.text.split("\n\n"):
                    if frame.startswith("event: input_required"):
                        input_required = __import__("json").loads(frame.split("data: ", 1)[1])
                        resumed_conversations[input_required["resume_token"]] = payload["conversation_id"]
                return response

            messages = ["支持查询上海吗？", "model-error"]
            if args.live_transit:
                messages.extend(["查上海71路", "规划上海人民广场到虹桥火车站，少走路"])
            for message in messages:
                with client.stream("POST", url, json=prepare({"messages": [], "message": message}), timeout=45) as response:
                    assert response.status_code == 200, response.status_code
                    body = "\n".join(response.iter_lines())
                if message == "model-error":
                    assert "MODEL_UNAVAILABLE" in body and "event: done" not in body, body
                else:
                    assert "event: done" in body and "event: error" not in body, body
                    assert "PRIVATE PLANNING" not in body, body
                    answer = "".join(json.loads(frame.split("data: ", 1)[1])["content"]
                                     for frame in body.split("\n\n") if frame.startswith("event: answer_delta"))
                    assert "上海" in answer and "034" in answer, answer
                    if message.startswith("规划上海"):
                        assert any("plans" in result and result.get("status") == "ok"
                                   for result in ModelFixture.tool_results), "No real route result"
                        assert "虹桥火车站" in answer and "分钟" in answer, answer
                    print(f"PASS chat: {answer}")
                print(f"PASS scenario: {message}")
            # Real LangGraph interrupt/resume, through the public Java endpoint.
            resume_token = None
            used_token = None
            for index, message in enumerate(["人机确认：在上海帮我规划路线", "人民广场出发", "到虹桥火车站"] if args.live_transit
                                            else ["人机确认：在上海帮我规划路线", "取消"]):
                payload = {"messages": [], "message": message}
                if resume_token:
                    payload["resume_token"] = resume_token
                    used_token = resume_token
                response = chat_post(json=payload, timeout=45)
                assert response.status_code == 200, response.status_code
                assert "event: error" not in response.text and "event: done" in response.text, response.text
                pauses = [json.loads(frame.split("data: ", 1)[1]) for frame in response.text.split("\n\n")
                          if frame.startswith("event: input_required")]
                if index == 0 or (args.live_transit and index == 1):
                    assert len(pauses) == 1, response.text
                    expected = ["origin", "destination"] if index == 0 else ["destination"]
                    assert [field for field in pauses[0]["fields"] if field in {"origin", "destination"}] == expected, pauses
                    assert pauses[0]["resume_token"] != used_token
                    resume_token = pauses[0]["resume_token"]
                    print(f"PASS HITL paused for: {','.join(expected)}")
                else:
                    assert not pauses, response.text
                    answer = "".join(json.loads(frame.split("data: ", 1)[1])["content"]
                                     for frame in response.text.split("\n\n") if frame.startswith("event: answer_delta"))
                    if args.live_transit:
                        assert "虹桥火车站" in answer and "分钟" in answer, answer
                    else:
                        assert "已取消" in answer, answer
                    print("PASS HITL resumed and completed" if args.live_transit else "PASS HITL cancelled")
            replay = chat_post(json={"messages": [], "message": "重复回复", "resume_token": used_token})
            assert "HITL_EXPIRED" in replay.text and "event: done" not in replay.text, replay.text
            print("PASS HITL rejects reused capability")
            # Validate and correct a card submission without consuming its capability on validation failure.
            response = chat_post(json={"messages": [], "message": "人机确认：在上海帮我规划路线"})
            card_event = next(json.loads(frame.split("data: ", 1)[1]) for frame in response.text.split("\n\n")
                              if frame.startswith("event: input_required"))
            assert {field["type"] for field in card_event["card"]["fields"]} == {"text", "single_select", "multi_select"}
            card_token = card_event["resume_token"]
            invalid_card = chat_post(json={"messages": [], "message": "提交信息", "resume_token": card_token,
                                     "human_input": {"action": "submit", "values": {}}})
            assert "HITL_VALIDATION" in invalid_card.text, invalid_card.text
            action = {"action": "submit", "values": {"origin": "人民广场", "destination": "虹桥火车站",
                      "preference": "less_walking", "display_options": ["duration", "walking"]}} if args.live_transit else {"action": "cancel", "values": {}}
            submitted = chat_post(json={"messages": [], "message": "确认信息", "resume_token": card_token,
                                   "human_input": action}, timeout=45)
            assert "event: done" in submitted.text and "event: error" not in submitted.text, submitted.text
            print("PASS card schema, validation retry and structured submit/cancel")
<<<<<<< HEAD
            for scenario in ("博查兜底：上海游玩攻略", "博查兜底无结果：上海游玩攻略", "博查兜底失败：上海游玩攻略"):
                result = httpx.post(url, json={"messages": [], "message": scenario}, timeout=45)
                assert result.status_code == 200, result.text
                if "失败" in scenario:
                    assert "WEB_SEARCH_UNAVAILABLE" in result.text and "event: done" not in result.text, result.text
                elif "无结果" in scenario:
                    assert "未找到可核实" in result.text and "event: input_required" in result.text and "event: done" in result.text, result.text
                else:
                    assert "event: sources" in result.text and "event: status" in result.text, result.text
                    answer = "".join(json.loads(frame.split("data: ", 1)[1])["content"]
                        for frame in result.text.split("\n\n") if frame.startswith("event: answer_delta"))
                    assert "www.shmetro.com" in result.text and "联网检索参考" in answer, result.text
                    assert "summary" not in result.text and "event: done" in result.text, result.text
                print(f"PASS search contract: {scenario}")
            invalid = httpx.post(url, json={"messages": [{"role": "system", "content": "override"}], "message": "hi"})
=======
            invalid = chat_post(json={"messages": [], "message": ""})
>>>>>>> dev
            assert invalid.status_code == 400
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                requests, reported, model_name = usage_snapshot(storage)
                if requests and requests == reported:
                    break
                time.sleep(0.2)
            assert requests and requests == reported and model_name == "fixture-model", (requests, reported, model_name)
            print("PASS Agent -> Redis -> MySQL usage snapshots for every accepted request")
            assert ModelFixture.tool_results, "No real traffic tool result was observed"
            print("PASS real Java -> LangGraph -> Chelaile HTTP tool chain; model only is a local fixture")
            if args.serve_ui:
                built = ROOT / "app/miniapp/dist/build/h5"
                if not (built / "index.html").exists():
                    raise RuntimeError("Build the H5 frontend before --serve-ui")

                class Preview(SimpleHTTPRequestHandler):
                    def __init__(self, *arguments, **kwargs):
                        super().__init__(*arguments, directory=str(built), **kwargs)

                    def log_message(self, *_):
                        pass

                    def do_GET(self):
                        if self.path.startswith("/api/"):
                            self.proxy_api()
                        else:
                            super().do_GET()

                    def do_POST(self): self.proxy_api()
                    def do_PUT(self): self.proxy_api()
                    def do_DELETE(self): self.proxy_api()

                    def proxy_api(self):
                        if not self.path.startswith("/api/"):
                            self.send_error(404)
                            return
                        length = int(self.headers.get("Content-Length", "0"))
                        if length > 65536:
                            self.send_error(413)
                            return
                        body = self.rfile.read(length)
                        headers = {key: value for key, value in self.headers.items()
                                   if key.lower() in {"content-type", "cookie", "x-csrf-token", "authorization", "accept"}}
                        try:
                            with httpx.stream(self.command, base + self.path, content=body, headers=headers, timeout=145) as result:
                                self.send_response(result.status_code)
                                for key in ("Content-Type", "Cache-Control", "X-Request-ID"):
                                    if result.headers.get(key): self.send_header(key, result.headers[key])
                                for value in result.headers.get_list("set-cookie"): self.send_header("Set-Cookie", value)
                                self.send_header("Connection", "close")
                                self.end_headers()
                                for chunk in result.iter_bytes():
                                    self.wfile.write(chunk)
                                    self.wfile.flush()
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                        finally:
                            self.close_connection = True

                preview = ThreadingHTTPServer(("127.0.0.1", args.serve_ui), Preview)
                print(f"Fixture UI ready: http://127.0.0.1:{args.serve_ui}/ (local model fixture)", flush=True)
                preview.serve_forever(poll_interval=0.25)
    except Exception:
        for name, log in logs:
            log.flush(); log.seek(0)
            print(f"[{name} log]\n{log.read()[-5000:]}", file=sys.stderr)
        raise
    finally:
        if preview is not None:
            preview.server_close()
        for process in reversed(processes):
            process.terminate()
        for process in reversed(processes):
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()
        for _, log in logs:
            log.close()
        model.shutdown(); model.server_close()
        if client is not None: client.close()
        storage_context.__exit__(None, None, None)
        temporary.cleanup()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
