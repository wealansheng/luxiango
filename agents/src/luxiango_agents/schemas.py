from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import Settings


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("empty content")
        return value


class HumanSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["submit", "cancel"]
    values: dict[str, str | list[str]] = Field(default_factory=dict)

    @field_validator("values")
    @classmethod
    def bounded(cls, values):
        if len(values) > 8:
            raise ValueError("too many values")
        for key, value in values.items():
            if len(key) > 40 or (isinstance(value, str) and len(value) > 160):
                raise ValueError("value too long")
            if isinstance(value, list) and (len(value) > 4 or any(len(item) > 40 for item in value)):
                raise ValueError("invalid selections")
        return values


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    messages: list[HistoryMessage]
    message: str = Field(min_length=1)
    resume_token: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{43}$")
    human_input: HumanSubmission | None = None

    @model_validator(mode="after")
    def requires_resume(self):
        if self.human_input is not None and self.resume_token is None:
            raise ValueError("human_input requires resume_token")
        return self

    @field_validator("message")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("empty message")
        return value

    def check_budget(self, settings: Settings) -> None:
        texts = [m.content for m in self.messages] + [self.message]
        if len(self.messages) > settings.max_history_messages:
            raise ValueError("历史消息过多，请新建对话。")
        if any(len(text) > settings.max_message_chars for text in texts):
            raise ValueError("单条消息过长，请缩短后发送。")
        if sum(map(len, texts)) > settings.max_context_chars:
            raise ValueError("对话上下文过长，请新建对话。")
