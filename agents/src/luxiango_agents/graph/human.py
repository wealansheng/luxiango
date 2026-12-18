"""人机确认卡片及进程内暂停凭据：限制数量和有效期，不提供重启后的恢复。"""
import secrets
import time
from dataclasses import dataclass, field
from typing import Callable

from ..errors import ChatError


@dataclass(frozen=True)
class InputRequired:
    question: str
    fields: list[str]
    resume_token: str
    card: dict = field(default_factory=dict)


class PendingInputs:
    # token 只映射内部线程与到期时间，客户端拿不到检查点标识。
    def __init__(self, capacity: int, ttl: float, delete: Callable[[str], None], clock=time.monotonic):
        self.capacity, self.ttl, self.delete, self.clock = capacity, ttl, delete, clock
        self.entries: dict[str, tuple[str, float]] = {}

    def prune(self) -> None:
        # 在后续请求中惰性清理过期凭据，同时删除对应检查点。
        now = self.clock()
        for token, (thread, deadline) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[token]
                self.delete(thread)

    def issue(self, thread: str) -> str:
        self.prune()
        if len(self.entries) >= self.capacity:
            raise ChatError("HITL_CAPACITY", "等待补充信息的会话较多，请稍后重新描述路线需求。")
        token = secrets.token_urlsafe(32)
        self.entries[token] = (thread, self.clock() + self.ttl)
        return token

    def claim(self, token: str) -> str:
        # pop 保证凭据只消费一次；后续恢复再次暂停时签发新凭据。
        self.prune()
        entry = self.entries.pop(token, None)
        if entry is None:
            raise ChatError("HITL_EXPIRED", "本次信息确认已过期或已使用，请重新发送路线需求。")
        return entry[0]

    def peek(self, token: str) -> str:
        # 只查看不消费，用于提交前校验，避免填错表单就丢失暂停状态。
        self.prune()
        entry = self.entries.get(token)
        if entry is None:
            raise ChatError("HITL_EXPIRED", "本次信息确认已过期或已使用，请重新发送路线需求。")
        return entry[0]


def validate_custom_values(pending: dict, values: dict, custom_values: dict) -> dict:
    controls = {control["key"]: control for control in pending["card"]["fields"]}
    result = {}
    for key, value in custom_values.items():
        control = controls.get(key)
        if (not control or control["type"] == "text" or not isinstance(value, str) or len(value) > 160):
            raise ChatError("HITL_VALIDATION", "其他输入字段无效。")
        condition = control.get("visible_when")
        if condition and values.get(condition["field"]) != condition["value"]:
            if value.strip():
                raise ChatError("HITL_VALIDATION", "请只填写当前显示的字段。")
            continue
        if value.strip():
            result[key] = value.strip()
    return result


def validate_submission(pending: dict, values: dict, custom_values: dict | None = None) -> dict:
    """按检查点保存的卡片校验，不能信任客户端自报的字段、标签或候选地址。"""
    controls = pending["card"]["fields"]
    custom_values = validate_custom_values(pending, values, custom_values or {})
    allowed = {control["key"] for control in controls}
    if set(values) - allowed:
        raise ChatError("HITL_VALIDATION", "提交内容包含未知字段，请重新填写。")
    result = {}
    for control in controls:
        key = control["key"]
        condition = control.get("visible_when")
        # 隐藏项不参与必填检查，也不允许借隐藏字段覆盖已选择的地点。
        if condition and values.get(condition["field"]) != condition["value"]:
            if values.get(key) not in (None, "", []):
                raise ChatError("HITL_VALIDATION", "请只填写当前显示的字段。")
            continue
        value = values.get(key, control.get("default", ""))
        if control["type"] == "text":
            if not isinstance(value, str) or len(value) > control["max_length"]:
                raise ChatError("HITL_VALIDATION", f"{control['label']}格式不正确。")
            value = value.strip()
        else:
            custom = custom_values.get(key, "")
            permitted = {item["value"] for item in control["options"]}
            if control["type"] == "single_select":
                if custom:
                    value = values.get(key, "")
                    if value:
                        raise ChatError("HITL_VALIDATION", f"{control['label']}请选择选项或填写其他，不能同时提交。")
                if not isinstance(value, str) or value and value not in permitted:
                    raise ChatError("HITL_VALIDATION", f"请选择有效的{control['label']}。")
            elif (not isinstance(value, list) or any(not isinstance(item, str) or item not in permitted for item in value)
                  or len(value) != len(set(value)) or len(value) + bool(custom) > 4):
                raise ChatError("HITL_VALIDATION", f"请选择有效的{control['label']}。")
        if control["required"] and not value and not custom_values.get(key):
            raise ChatError("HITL_VALIDATION", f"请填写或选择{control['label']}。")
        result[key] = value
    return result


def submission_summary(pending: dict, values: dict, custom_values: dict | None = None) -> str:
    # 为模型上下文生成可读摘要，保留选项含义而不是仅暴露 choice_0 等内部标识。
    parts = []
    for control in pending["card"]["fields"]:
        value = values.get(control["key"])
        custom = (custom_values or {}).get(control["key"], "")
        if (value is None or value == "") and not custom:
            continue
        labels = {item["value"]: item["label"] + (f"（{item['description']}）" if item.get("description") else "")
                  for item in control.get("options", [])}
        formatted = "、".join(labels[item] for item in value) if isinstance(value, list) else labels.get(value, value)
        if custom:
            formatted = (formatted + "、" if formatted else "") + "其他：" + custom
        parts.append(f"{control['label']}：{formatted or '未选择'}")
    return "；".join(parts) or "已提交信息"
