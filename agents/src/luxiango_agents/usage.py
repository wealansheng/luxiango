"""聊天请求级用量中间件：聚合模型 token 和实际联网搜索次数，仅在控制台输出。"""
import json
import asyncio
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.outputs import LLMResult
from starlette.types import ASGIApp, Receive, Scope, Send


@dataclass
class RequestUsage:
    total_token: int = 0
    search_count: int = 0
    token_reported: bool = False
    missing_token_runs: set[str] = field(default_factory=set, repr=False)
    _runs: dict[str, int] = field(default_factory=dict, repr=False)
    _lock: Lock = field(default_factory=Lock, repr=False)

    def add_tokens(self, run_id, total: int) -> None:
        # 同一次模型运行的重复回调不重复累计；若收到更新的累计值，只补记差额。
        with self._lock:
            self.token_reported = True
            self.missing_token_runs.discard(str(run_id))
            key = str(run_id)
            previous = self._runs.get(key, 0)
            self.total_token += max(0, total - previous)
            self._runs[key] = max(previous, total)

    def add_search(self) -> None:
        with self._lock:
            self.search_count += 1

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {"total_token": self.total_token, "search_count": self.search_count}


# 可变统计对象随异步任务上下文传播；不同请求拥有不同对象，不能使用进程级累计计数。
current_usage: ContextVar[RequestUsage | None] = ContextVar("request_usage", default=None)


def _tokens(value) -> int | None:
    if not isinstance(value, dict):
        return None
    total = value.get("total_tokens")
    if type(total) is int and total >= 0:
        return total
    for input_key, output_key in (("input_tokens", "output_tokens"), ("prompt_tokens", "completion_tokens")):
        inputs, outputs = value.get(input_key), value.get(output_key)
        if type(inputs) is int and type(outputs) is int and inputs >= 0 and outputs >= 0:
            return inputs + outputs
    return None


def model_tokens(response: LLMResult) -> int | None:
    # 优先使用整次调用的供应商汇总；同一数据在元数据中重复出现时不能双算。
    output = response.llm_output or {}
    for key in ("token_usage", "usage"):
        total = _tokens(output.get(key))
        if total is not None:
            return total
    totals = []
    for generations in response.generations:
        for generation in generations:
            message = getattr(generation, "message", None)
            total = _tokens(getattr(message, "usage_metadata", None))
            if total is None:
                total = _tokens((getattr(message, "response_metadata", None) or {}).get("token_usage"))
            if total is not None:
                totals.append(total)
    return sum(totals) if totals else None


class TokenUsageCallback(AsyncCallbackHandler):
    async def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs) -> None:
        usage = current_usage.get()
        if usage is not None:
            usage.missing_token_runs.add(str(run_id))

    async def on_llm_start(self, serialized, prompts, *, run_id, **kwargs) -> None:
        usage = current_usage.get()
        if usage is not None:
            usage.missing_token_runs.add(str(run_id))

    async def on_llm_end(self, response: LLMResult, *, run_id, **kwargs) -> None:
        usage = current_usage.get()
        if usage is not None:
            total = model_tokens(response)
            if total is not None:
                usage.add_tokens(run_id, total)

    async def on_llm_error(self, error: BaseException, *, run_id, **kwargs) -> None:
        # 部分供应商失败时仍带已报告的用量；没有报告时不估算或伪造 token。
        response = kwargs.get("response")
        if isinstance(response, LLMResult):
            await self.on_llm_end(response, run_id=run_id)


token_usage_callback = TokenUsageCallback()


def record_search() -> None:
    usage = current_usage.get()
    if usage is not None:
        usage.add_search()


class UsageMiddleware:
    def __init__(self, app: ASGIApp, reporter=None, model_name: str = ""):
        self.app = app
        self.reporter, self.model_name = reporter, model_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") != "POST" or scope.get("path") != "/internal/v1/chat/stream":
            await self.app(scope, receive, send)
            return
        usage = RequestUsage()
        context = current_usage.set(usage)
        completed = False

        async def tracked_send(message):
            nonlocal completed
            if message.get("type") == "http.response.body" and b"event: done\n" in message.get("body", b""):
                completed = True
            await send(message)

        try:
            # 纯 ASGI 包装会等到 SSE 响应体和后台清理结束，不在返回响应头时提前统计。
            await self.app(scope, receive, tracked_send)
        finally:
            current_usage.reset(context)
            print(json.dumps(usage.snapshot()), flush=True)
            headers = dict(scope.get("headers", []))
            request_id = headers.get(b"x-request-id", b"").decode("ascii", errors="ignore")
            if self.reporter is not None and scope.get("luxiango_usage_authorized") and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", request_id):
                report = {**usage.snapshot(), "token_reported": usage.token_reported,
                          "model": self.model_name[:120], "partial": not completed or bool(usage.missing_token_runs)}
                # Shield the short report on disconnect so the gateway can reconcile consumed usage.
                task = asyncio.create_task(self.reporter.report(request_id, report))
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    await task
