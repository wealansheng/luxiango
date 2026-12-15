"""Bounded, process-local capabilities for paused LangGraph executions."""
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
    def __init__(self, capacity: int, ttl: float, delete: Callable[[str], None], clock=time.monotonic):
        self.capacity, self.ttl, self.delete, self.clock = capacity, ttl, delete, clock
        self.entries: dict[str, tuple[str, float]] = {}

    def prune(self) -> None:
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
        self.prune()
        entry = self.entries.pop(token, None)
        if entry is None:
            raise ChatError("HITL_EXPIRED", "本次信息确认已过期或已使用，请重新发送路线需求。")
        return entry[0]

    def peek(self, token: str) -> str:
        self.prune()
        entry = self.entries.get(token)
        if entry is None:
            raise ChatError("HITL_EXPIRED", "本次信息确认已过期或已使用，请重新发送路线需求。")
        return entry[0]


FIELD_LABELS = {"city": "城市", "origin": "起点", "destination": "终点"}
DEFAULT_DISPLAY = ["duration", "walking", "transfers"]
DISPLAY_LABELS = {"duration": "预计耗时", "walking": "步行距离", "transfers": "换乘信息", "alternatives": "其他方案"}
PREFERENCE_LABELS = {"recommended": "综合推荐", "fewer_transfers": "少换乘", "less_walking": "少步行", "fastest": "候选中更快"}


def options(labels: dict) -> list[dict]:
    return [{"value": key, "label": label} for key, label in labels.items()]


def preference_fields(route: dict, display: list[str] | None) -> list[dict]:
    return [
        {"key": "preference", "type": "single_select", "label": "路线偏好", "required": True,
         "options": options(PREFERENCE_LABELS), "default": route.get("preference") or "recommended"},
        {"key": "display_options", "type": "multi_select", "label": "希望展示的信息", "required": False,
         "options": options(DISPLAY_LABELS), "default": list(DEFAULT_DISPLAY if display is None else display)},
    ]


def text_field(key: str, *, visible_when: dict | None = None) -> dict:
    value = {"key": key, "type": "text", "label": FIELD_LABELS[key], "required": True,
             "placeholder": f"请输入{FIELD_LABELS[key]}名称或地址" if key != "city" else "请输入城市，例如上海",
             "max_length": 40 if key == "city" else 100, "default": ""}
    if visible_when:
        value["visible_when"] = visible_when
    return value


def missing_input(route: dict, display: list[str] | None = None) -> dict:
    fields = [field for field in FIELD_LABELS if not route.get(field, "").strip()]
    names = "、".join(FIELD_LABELS[field] for field in fields)
    return {"fields": fields, "question": f"请补充{names}，我会继续为你规划路线。也可以在下方卡片填写并提交。",
            "card": {"title": "完善出行信息", "submit_label": "继续规划", "cancel_label": "取消",
                     "fields": [*[text_field(key) for key in fields], *preference_fields(route, display)]}}


def ambiguous_input(result: dict, route: dict | None = None, display: list[str] | None = None) -> dict:
    field = result["field"]
    question = result["message"]
    candidates = result.get("candidates", [])
    if candidates:
        question += "\n" + "\n".join(
            f"{index}. {item['name']}" + (f"（{item.get('address') or item.get('district')}）"
                                         if item.get("address") or item.get("district") else "")
            for index, item in enumerate(candidates, 1)
        )
    controls = [text_field(field)]
    if candidates:
        choice_key = f"{field}_choice"
        controls = [
            {"key": choice_key, "type": "single_select", "label": f"确认{FIELD_LABELS[field]}", "required": True,
             "default": "", "options": [
                 {"value": f"choice_{index}", "label": item["name"],
                  "description": item.get("address") or item.get("district") or ""}
                 for index, item in enumerate(candidates)
             ] + [{"value": "custom", "label": "其他地点", "description": "手动输入名称或地址"}]},
            text_field(field, visible_when={"field": choice_key, "value": "custom"}),
        ]
    return {"fields": [field], "question": question + "\n请在下方卡片选择或补充，也可以直接回复。",
            "choices": candidates, "choice_field": field,
            "card": {"title": "确认出行地点", "submit_label": "确认并继续", "cancel_label": "取消",
                     "fields": [*controls, *preference_fields(route or {}, display)]}}


def validate_submission(pending: dict, values: dict) -> dict:
    """Validate against the saved schema; client labels or candidate addresses are never trusted."""
    controls = pending["card"]["fields"]
    allowed = {control["key"] for control in controls}
    if set(values) - allowed:
        raise ChatError("HITL_VALIDATION", "提交内容包含未知字段，请重新填写。")
    result = {}
    for control in controls:
        key = control["key"]
        condition = control.get("visible_when")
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
            permitted = {item["value"] for item in control["options"]}
            if control["type"] == "single_select":
                if not isinstance(value, str) or value and value not in permitted:
                    raise ChatError("HITL_VALIDATION", f"请选择有效的{control['label']}。")
            elif (not isinstance(value, list) or any(not isinstance(item, str) or item not in permitted for item in value)
                  or len(value) != len(set(value))):
                raise ChatError("HITL_VALIDATION", f"请选择有效的{control['label']}。")
        if control["required"] and not value:
            raise ChatError("HITL_VALIDATION", f"请填写或选择{control['label']}。")
        result[key] = value
    return result


def submission_route(pending: dict, values: dict) -> dict:
    route = {key: value for key, value in values.items() if key in (*FIELD_LABELS, "preference")}
    for key in ("origin", "destination"):
        if key in route:
            route[f"{key}_address"] = ""
    field_name = pending.get("choice_field")
    selection = values.get(f"{field_name}_choice", "")
    if selection.startswith("choice_"):
        candidate = pending["choices"][int(selection.removeprefix("choice_"))]
        route[field_name] = candidate["name"]
        if field_name != "city":
            route[f"{field_name}_address"] = candidate.get("address") or candidate.get("district") or ""
    return route


def submission_summary(pending: dict, values: dict) -> str:
    parts = []
    for control in pending["card"]["fields"]:
        value = values.get(control["key"])
        if value is None or value == "":
            continue
        labels = {item["value"]: item["label"] + (f"（{item['description']}）" if item.get("description") else "")
                  for item in control.get("options", [])}
        formatted = "、".join(labels[item] for item in value) if isinstance(value, list) else labels.get(value, value)
        parts.append(f"{control['label']}：{formatted or '不展示附加信息'}")
    return "；".join(parts) or "已确认出行信息"
