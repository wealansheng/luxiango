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
    sink = current_tool_log_sink.get()
    if callable(sink):
        sink(event.data)


def summarize(value, limit: int = MAX_LOG_CHARS) -> str:
    """Serialize tool arguments or results without letting large values enter the stream."""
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
        text = str(name)
        self.name = text if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,79}", text) else "unknown_tool"
        self.args = args
        self.started = time.monotonic()
        self.started_at = datetime.now(UTC).isoformat()

    def event(self, status: str, *, result=None, error_code: str = "") -> BusinessEvent:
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
