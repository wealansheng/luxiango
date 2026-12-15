from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    messages: list[HistoryMessage]
    message: str = Field(min_length=1)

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
