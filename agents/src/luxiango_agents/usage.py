"""聊天请求级用量中间件：聚合模型 token、模型调用次数、工具执行次数与腾讯地图 API 请求次数，回传后端，不在控制台输出。"""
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
    """一次聊天请求内的用量累计器。

    - total_token：所有模型运行返回的已报告 token 总和；
    - model_calls：模型运行次数，按 run_id 去重；
    - tool_counts：实际执行的工具次数，按工具名分组；
    - tencent_api_counts：实际发起的腾讯地图接口请求次数，按端点分组。
    """

    total_token: int = 0
    model_calls: int = 0
    tool_counts: dict[str, int] = field(default_factory=dict)
    tencent_api_counts: dict[str, int] = field(default_factory=dict)
    token_reported: bool = False
    missing_token_runs: set[str] = field(default_factory=set, repr=False)
    _runs: dict[str, int] = field(default_factory=dict, repr=False)
    _model_runs: set[str] = field(default_factory=set, repr=False)
    _tool_runs: set[str] = field(default_factory=set, repr=False)
    _lock: Lock = field(default_factory=Lock, repr=False)

    def add_tokens(self, run_id, total: int) -> None:
        """累计一次模型运行的 token；同一 run_id 的重复回调只补记差额。"""
        # 同一次模型运行的重复回调不重复累计；若收到更新的累计值，只补记差额。
        with self._lock:
            self.token_reported = True
            self.missing_token_runs.discard(str(run_id))
            key = str(run_id)
            previous = self._runs.get(key, 0)
            self.total_token += max(0, total - previous)
            self._runs[key] = max(previous, total)

    def add_model(self, run_id) -> None:
        """记录一次模型运行；同一 run_id 只计一次，避免规划/回答回调重复计数。"""
        with self._lock:
            key = str(run_id)
            if key not in self._model_runs:
                self._model_runs.add(key)
                self.model_calls += 1

    def add_tool(self, name: str, run_id) -> None:
        """记录一次实际执行的工具；异常、超时或取消的调用也会在开始时计数。"""
        with self._lock:
            key = str(run_id)
            if key not in self._tool_runs:
                self._tool_runs.add(key)
                self.tool_counts[name] = self.tool_counts.get(name, 0) + 1

    def add_tencent_api(self, operation: str) -> None:
        """记录一次腾讯地图 WebService 请求尝试，operation 为 place_search 或 transit。"""
        with self._lock:
            self.tencent_api_counts[operation] = self.tencent_api_counts.get(operation, 0) + 1

    def snapshot(self) -> dict:
        """生成可序列化的用量快照；不包含对话内容、密钥或模型原始响应。"""
        with self._lock:
            return {
                "total_token": self.total_token,
                "model_calls": self.model_calls,
                "tool_calls": sum(self.tool_counts.values()),
                "tool_counts": dict(self.tool_counts),
                "tencent_api_calls": sum(self.tencent_api_counts.values()),
                "tencent_api_counts": dict(self.tencent_api_counts),
            }


# 可变统计对象随异步任务上下文传播；不同请求拥有不同对象，不能使用进程级累计计数。
current_usage: ContextVar[RequestUsage | None] = ContextVar("request_usage", default=None)


def record_tool(name: str, run_id) -> None:
    usage = current_usage.get()
    if usage is not None:
        usage.add_tool(name, run_id)


def record_tencent_api(operation: str) -> None:
    usage = current_usage.get()
    if usage is not None:
        usage.add_tencent_api(operation)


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
    """LangChain 回调：统计模型 token、模型调用次数和工具执行次数。

    用量对象保存在 ContextVar 中，因此并发请求之间互不影响；回调可能被同一运行
    触发多次，累计器内部按 run_id 去重。
    """

    async def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs) -> None:
        usage = current_usage.get()
        if usage is not None:
            usage.add_model(run_id)
            usage.missing_token_runs.add(str(run_id))

    async def on_llm_start(self, serialized, prompts, *, run_id, **kwargs) -> None:
        usage = current_usage.get()
        if usage is not None:
            usage.add_model(run_id)
            usage.missing_token_runs.add(str(run_id))

    async def on_tool_start(self, serialized, input_str, *, run_id, **kwargs) -> None:
        name = (serialized or {}).get("name") or kwargs.get("name") or "unknown"
        record_tool(str(name)[:80], run_id)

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


class UsageMiddleware:
    """纯 ASGI 用量中间件。

    只拦截内部聊天流，在响应体结束后把快照交给 Redis 回传器；不打印到控制台，
    也不修改 Agent 返回的 SSE 内容。健康检查等其他请求直接透传。
    """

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
            headers = dict(scope.get("headers", []))
            request_id = headers.get(b"x-request-id", b"").decode("ascii", errors="ignore")
            if (self.reporter is not None and scope.get("luxiango_usage_authorized")
                    and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", request_id)):
                report = {
                    **usage.snapshot(),
                    "token_reported": usage.token_reported,
                    "model": self.model_name[:120],
                    "partial": not completed or bool(usage.missing_token_runs),
                }
                # 断线时也要尽量发出短报告，便于网关核对已经消耗的用量。
                task = asyncio.create_task(self.reporter.report(request_id, report))
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    await task
