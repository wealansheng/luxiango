"""同一模型配置上的四个独立角色：隔离提示词、工具权限和结构化交接。"""
import json
from typing import Literal
from uuid import uuid4

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field

from .prompts import AGENT_PROMPTS, COMMON_PROMPT


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    goal: str = Field(min_length=1, max_length=500)
    tasks: list[str] = Field(min_length=1, max_length=8)
    confirmed_context: list[str] = Field(default_factory=list, max_length=16)
    query_kind: Literal["chat", "transit", "web", "mixed"]


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["traffic", "web", "user", "general"]
    text: str = Field(min_length=1, max_length=1600)
    source_ids: list[str] = Field(default_factory=list, max_length=5)


class IntegrationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    facts: list[Fact] = Field(default_factory=list, max_length=20)
    answer_outline: list[str] = Field(default_factory=list, max_length=12)
    limitations: list[str] = Field(default_factory=list, max_length=8)
    next_action: Literal["answer", "replan"]
    reason: str = Field(default="", max_length=500)


# 完成工具只用于结构化交接，由编排层校验并写入状态，不作为业务工具执行。
COMPLETIONS = {
    "analyze": ("submit_analysis", AnalysisResult),
    "integrate": ("submit_integration", IntegrationResult),
}


def data_messages(name: str, data: dict):
    """交接和网页资料使用配对工具消息承载，不能提升成系统指令。"""
    identifier = uuid4().hex
    return [AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": identifier, "type": "tool_call"}]),
            ToolMessage(tool_call_id=identifier, name=name, content=json.dumps(data, ensure_ascii=False))]


class StageAgent:
    def __init__(self, name: str, model, tools: list):
        self.name = name
        self.completion = COMPLETIONS.get(name)
        allowed = list(tools)
        if self.completion:
            tool_name, schema = self.completion
            allowed.append({"name": tool_name, "description": f"提交{name}阶段的结构化交接结果。",
                            "parameters": schema.model_json_schema()})
        self.tool_names = {item["name"] if isinstance(item, dict) else item.name for item in allowed}
        self.model = model.bind_tools(allowed) if allowed else model

    async def ainvoke(self, messages, handoff: dict, feedback=()):
        # 每次仅注入当前角色职责，避免规划/整合规则残留成后续角色的系统提示。
        prompt = SystemMessage(content=COMMON_PROMPT + "\n\n" + AGENT_PROMPTS[self.name])
        return await self.model.ainvoke([prompt, *messages, *data_messages("agent_handoff", handoff), *feedback])
