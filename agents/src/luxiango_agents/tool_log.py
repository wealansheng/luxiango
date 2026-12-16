"""工具调用日志：把每次工具执行整理成有界、可展示的日志，写入会话记录供管理后台查看。"""
import json
import re
import time
from contextvars import ContextVar
from datetime import UTC, datetime

from .events import BusinessEvent

MAX_LOG_CHARS = 4000

# 由 HTTP 层为每个聊天请求设置收集器；图节点只发布日志，测试和离线调用不会产生控制台输出。
current_tool_log_sink: ContextVar[object | None] = ContextVar("tool_log_sink", default=None)


def publish(event: BusinessEvent) -> None:
    """把工具日志发布给当前请求的收集器。

    HTTP 层会在处理聊天流时设置 sink；离线单测或直接调用图节点时没有 sink，
    此时静默丢弃日志，避免把日志打印到控制台或污染图输出。
    """
    sink = current_tool_log_sink.get()
    if callable(sink):
        sink(event.data)


def summarize(value, limit: int = MAX_LOG_CHARS) -> str:
    """把工具参数或结果序列化为字符串，并限制长度。

    参数和结果来自模型或上游服务，可能包含很大的对象；这里统一转成文本并截断，
    避免单条 SSE 事件或数据库 artifacts 无限增长。截断只影响日志展示，不影响真实工具结果。
    """
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ToolLog:
    """一次工具调用的计时器和事件载荷；由调用方在结果确定后发出 tool_log 事件。"""

    def __init__(self, name: str, args):
        """创建一次工具日志的计时器；name 会按后端契约清洗成安全标识符。"""
        text = str(name)
        self.name = text if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,79}", text) else "unknown_tool"
        self.args = args
        self.started = time.monotonic()
        self.started_at = datetime.now(UTC).isoformat()

    def event(self, status: str, *, result=None, error_code: str = "") -> BusinessEvent:
        """生成 tool_log 业务事件；status 为 ok/error/invalid_arguments/skipped。"""
        code = str(error_code)
        if not re.fullmatch(r"[A-Z0-9_]{0,64}", code):
            code = "ERROR"
        return BusinessEvent("tool_log", {
            "name": self.name,
            "args": summarize(self.args),
            "status": status,
            "result": summarize(result) if result is not None else "",
            "error_code": code,
            "duration_ms": max(0, int((time.monotonic() - self.started) * 1000)),
            "started_at": self.started_at,
        })
