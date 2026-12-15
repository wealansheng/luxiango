from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    agent_api_token: SecretStr = SecretStr("")
    model_base_url: str = "https://api.openai.com/v1"
    model_name: str = "gpt-4.1-mini"
    model_api_key: SecretStr = SecretStr("")
    chelaile_base_url: str = "http://127.0.0.1:8787"
    chelaile_api_key: SecretStr = SecretStr("")
    max_body_bytes: int = Field(65536, ge=1024)
    max_history_messages: int = Field(40, ge=0, le=200)
    max_message_chars: int = Field(8000, ge=1)
    max_context_chars: int = Field(16000, ge=1)
    max_tool_calls: int = Field(4, ge=1, le=20)
    max_output_tokens: int = Field(1024, ge=1)
    max_concurrent_requests: int = Field(8, ge=1)
    max_pending_inputs: int = Field(128, ge=1, le=10000)
    human_input_ttl_seconds: float = Field(900, gt=0)
    request_timeout_seconds: float = Field(120, gt=0)
    provider_timeout_seconds: float = Field(20, gt=0)

    @property
    def ready(self) -> bool:
        return bool(self.agent_api_token.get_secret_value() and self.model_api_key.get_secret_value())
