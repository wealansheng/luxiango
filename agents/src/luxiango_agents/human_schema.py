"""Agent 自主发起人机交互的结构化契约，不包含固定的业务字段或表单模板。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Condition(Contract):
    field: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=40)


class HumanOption(Contract):
    value: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=160, pattern=r"\S")
    description: str | None = Field(default=None, max_length=160)


class HumanField(Contract):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$", description="本次交互自定义的稳定字段名，例如 budget 或 trip_days")
    label: str = Field(min_length=1, max_length=160, pattern=r"\S")
    required: bool = True
    visible_when: Condition | None = None

    @field_validator("key")
    @classmethod
    def safe_key(cls, value):
        if value in {"constructor", "prototype"}:
            raise ValueError("reserved field key")
        return value


class TextField(HumanField):
    type: Literal["text"]
    placeholder: str | None = Field(default=None, max_length=160)
    max_length: int = Field(default=100, ge=1, le=160)
    default: str = Field(default="", max_length=160)


class SingleField(HumanField):
    type: Literal["single_select"]
    options: list[HumanOption] = Field(min_length=1, max_length=8)
    default: str = Field(default="", max_length=40)


class MultiField(HumanField):
    type: Literal["multi_select"]
    options: list[HumanOption] = Field(min_length=1, max_length=8)
    default: list[str] = Field(default_factory=list, max_length=4)


class HumanCard(Contract):
    title: str = Field(min_length=1, max_length=80, pattern=r"\S")
    submit_label: str = Field(default="提交", min_length=1, max_length=40)
    cancel_label: str = Field(default="取消", min_length=1, max_length=40)
    fields: list[Annotated[TextField | SingleField | MultiField, Field(discriminator="type")]] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def coherent(self):
        # 只校验通用协议：键唯一、选项默认值合法、条件项只依赖前面的单选字段。
        previous = {}
        for item in self.fields:
            if item.key in previous:
                raise ValueError("duplicate field key")
            if isinstance(item, TextField):
                if len(item.default) > item.max_length:
                    raise ValueError("text default exceeds limit")
            else:
                options = {option.value for option in item.options}
                if len(options) != len(item.options):
                    raise ValueError("duplicate option value")
                selected = item.default if isinstance(item, MultiField) else [item.default] if item.default else []
                if len(set(selected)) != len(selected) or any(value not in options for value in selected):
                    raise ValueError("invalid default selection")
            if item.visible_when:
                parent = previous.get(item.visible_when.field)
                if not isinstance(parent, SingleField) or item.visible_when.value not in {option.value for option in parent.options}:
                    raise ValueError("condition must reference an earlier single-select option")
            previous[item.key] = item
        return self


class HumanInputRequest(Contract):
    question: str = Field(min_length=1, max_length=600, pattern=r"\S", description="向用户说明需要补充或选择什么，不包含内部推理；优先基于真实候选生成单选或多选，控件自带其他输入框，不生成重复其他项；不能可靠枚举时用文本，城市字段由用户输入")
    card: HumanCard

    def pending(self) -> dict:
        value = self.model_dump(exclude_none=True)
        value["fields"] = [item.key for item in self.card.fields]
        return value
