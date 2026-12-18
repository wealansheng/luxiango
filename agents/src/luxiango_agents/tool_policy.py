"""Backend-owned, request-scoped tool policy; never mutate shared tools or models."""
import re
from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TOOL_NAMES = ("plan_transit_route", "plan_map_route", "list_cities", "search_transit", "request_human_input", "nearby_stops", "line_detail", "nearest_bus")
ROUTE_TOOLS = {"plan_transit_route", "plan_map_route"}


class ToolSetting(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Literal["plan_transit_route", "plan_map_route", "list_cities", "search_transit", "request_human_input", "nearby_stops", "line_detail", "nearest_bus"]
    enabled: bool
    priority: int = Field(ge=1, le=999)
    prompt: str = Field(max_length=4000)


class ToolPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tools: list[ToolSetting] = Field(min_length=8, max_length=8)
    planning_prompt: str = Field(max_length=8000)
    map_fallback_enabled: bool

    @model_validator(mode="after")
    def valid_tools(self):
        if {tool.name for tool in self.tools} != set(TOOL_NAMES) or len({tool.priority for tool in self.tools}) != len(TOOL_NAMES):
            raise ValueError("all tools and unique priorities required")
        if not self.enabled("request_human_input"):
            raise ValueError("human input is required")
        if self.enabled("search_transit") and not self.enabled("list_cities"):
            raise ValueError("search_transit requires list_cities")
        return self

    def setting(self, name):
        return next((tool for tool in self.tools if tool.name == name), None)

    def enabled(self, name):
        tool = self.setting(name)
        return tool is not None and tool.enabled

    def route_tool(self, available, messages):
        candidates = [tool.name for tool in sorted(self.tools, key=lambda tool: tool.priority)
                      if tool.enabled and tool.name in ROUTE_TOOLS and tool.name in available]
        name, denied = self.route_preference(messages)
        if denied:
            return next((candidate for candidate in candidates if candidate != name), None)
        if name:
            return name if name in candidates else None
        return candidates[0] if candidates else None

    @staticmethod
    def route_preference(messages):
        # Preserve an explicit provider preference across clarification replies.
        for message in reversed(messages):
            if getattr(message, "type", None) != "human" or not isinstance(message.content, str):
                continue
            text = message.content
            matches = list(re.finditer(
                r"(?P<deny>不要|不想|请勿|禁止|别|不)?(?:再)?(?:使用|用|通过|选择|优先|调用)[\s\"“]*(?P<provider>腾讯地图|车来了|plan_map_route|plan_transit_route)|(?P<identifier>plan_map_route|plan_transit_route)", text))
            if matches:
                match = matches[-1]
                provider = match.group("provider") or match.group("identifier")
                name = "plan_map_route" if provider in {"腾讯地图", "plan_map_route"} else "plan_transit_route"
                return name, bool(match.group("deny"))
        return None, False

    def for_execution(self, messages):
        # A request to avoid maps must also prevent the primary tool's internal map fallback.
        if self.route_preference(messages) == ("plan_map_route", True):
            return self.model_copy(update={"map_fallback_enabled": False})
        return self

    def instructions(self, available):
        ordered = [tool.name for tool in sorted(self.tools, key=lambda tool: tool.priority) if tool.enabled and tool.name in available]
        return ("\n后台工具策略：可用工具按优先级从高到低为 " + "、".join(ordered)
                + "。仅在任务适用时选择工具；默认路线规划选择优先级最高的可用路线工具。"
                "用户明确指定工具且工具可用时尊重其选择；指定工具不可用时说明无法执行，不擅自替换。"
                "缺少城市、地点或存在歧义时仍必须先请求用户确认。禁用的工具不得调用。")


# Only set around a single tool execution, so automatic map fallback obeys the same policy.
executing_policy: ContextVar[ToolPolicy | None] = ContextVar("executing_tool_policy", default=None)
