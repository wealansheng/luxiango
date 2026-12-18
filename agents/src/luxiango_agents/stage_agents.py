"""同一模型配置上的四个独立角色：隔离提示词、工具权限和结构化交接。"""
import json
from typing import Literal
from uuid import uuid4

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field

from .prompts import AGENT_PROMPTS, COMMON_PROMPT
from .tool_policy import ToolPolicy


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    goal: str = Field(min_length=1, max_length=500)
    tasks: list[str] = Field(min_length=1, max_length=8)
    confirmed_context: list[str] = Field(default_factory=list, max_length=16)
    query_kind: Literal["chat", "transit", "unsupported", "mixed"]


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["traffic", "user", "general"]
    text: str = Field(min_length=1, max_length=1600)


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
    """交接资料使用配对工具消息承载，不能提升成系统指令。"""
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
        self.base_model = model
        self.tools = allowed
        self.model = model.bind_tools(allowed) if allowed else model

    async def ainvoke(self, messages, handoff: dict, feedback=(), policy: ToolPolicy | None = None):
        # 每次仅注入当前角色职责，避免规划/整合规则残留成后续角色的系统提示。
        role_prompt = policy.planning_prompt if policy and self.name == "plan" and policy.planning_prompt.strip() else AGENT_PROMPTS[self.name]
        model = self.model
        instructions = ""
        if policy:
            tools = []
            for tool in self.tools:
                if isinstance(tool, dict):
                    tools.append(tool)  # Internal structured handoffs cannot be disabled.
                    continue
                setting = policy.setting(tool.name)
                if setting and setting.enabled:
                    tools.append(tool.model_copy(update={"description": setting.prompt or tool.description}))
            tools.sort(key=lambda tool: policy.setting(tool.name).priority if not isinstance(tool, dict) else 1000)
            model = self.base_model.bind_tools(tools) if tools else self.base_model
            if self.name == "plan":
                instructions = policy.instructions({tool.name for tool in tools if not isinstance(tool, dict)})
        prompt = SystemMessage(content=COMMON_PROMPT + "\n\n" + role_prompt + instructions)
        return await model.ainvoke([prompt, *messages, *data_messages("agent_handoff", handoff), *feedback])
