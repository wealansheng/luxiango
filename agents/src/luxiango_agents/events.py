"""对外业务事件，与 LangGraph 内部的消息、更新和自定义流格式解耦。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class BusinessEvent:
    # 编排节点只描述事件名及载荷，统一由 HTTP 层编码为 SSE。
    name: str
    data: dict
