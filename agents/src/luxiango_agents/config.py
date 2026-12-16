from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # 从当前服务目录读取 .env，进程环境变量优先；密钥使用 SecretStr 避免常规输出泄露。
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    agent_api_token: SecretStr = SecretStr("")
    redis_host: str = "127.0.0.1"
    redis_port: int = Field(6379, ge=1, le=65535)
    redis_password: SecretStr = SecretStr("")
    redis_database: int = Field(0, ge=0, le=15)
    redis_namespace: str = Field("", pattern=r"^[A-Za-z0-9_:.-]{0,100}$")
    model_base_url: str = "https://api.openai.com/v1"
    model_name: str = "gpt-4.1-mini"
    model_api_key: SecretStr = SecretStr("")
    chelaile_base_url: str = "http://127.0.0.1:8787"
    chelaile_api_key: SecretStr = SecretStr("")
    # 腾讯地图仅供服务端兜底；未启用时不要求配置，也不发起地图请求。
    tencent_map_enabled: bool = False
    tencent_map_key: SecretStr = SecretStr("")
    tencent_map_timeout_seconds: float = Field(8, gt=0, le=30)
    tencent_map_budget_seconds: float = Field(20, gt=0, le=60)
    # 请求与上下文预算分开控制：HTTP 体积按字节，消息内容按字符计数。
    max_body_bytes: int = Field(65536, ge=1024)
    max_history_messages: int = Field(40, ge=0, le=200)
    max_message_chars: int = Field(8000, ge=1)
    max_context_chars: int = Field(16000, ge=1)
    max_tool_calls: int = Field(4, ge=1, le=20)
    # 人机交互不占业务查询额度；模型在单次请求内的连续规划另设预算，防止格式修正死循环。
    max_planning_steps: int = Field(12, ge=1, le=50)
    max_output_tokens: int = Field(1024, ge=1)
    max_concurrent_requests: int = Field(8, ge=1)
    # 人机确认只保存在当前进程内；限制暂停数量和存活时间，不提供持久化恢复。
    max_pending_inputs: int = Field(128, ge=1, le=10000)
    human_input_ttl_seconds: float = Field(900, gt=0)
    request_timeout_seconds: float = Field(120, gt=0)
    provider_timeout_seconds: float = Field(20, gt=0)
    # 环境变量和 .env 中的开关优先于此处默认值；搜索累计预算、单次和整轮超时独立限制。
    web_search_enabled: bool = True
    bocha_api_key: SecretStr = SecretStr("")
    bocha_base_url: str = "https://api.bocha.cn"
    web_search_timeout_seconds: float = Field(8, gt=0, le=30)
    web_search_budget_seconds: float = Field(20, gt=0, le=60)
    web_search_max_calls: int = Field(2, ge=1, le=2)
    web_search_max_results: int = Field(5, ge=1, le=5)

    @property
    def ready(self) -> bool:
        # 搜索关闭时不强制配置博查；就绪检查只验证配置，不消耗模型或搜索额度。
        return bool(self.agent_api_token.get_secret_value() and self.model_api_key.get_secret_value()
                    and (not self.web_search_enabled or self.bocha_api_key.get_secret_value())
                    and (not self.tencent_map_enabled or self.tencent_map_key.get_secret_value()))
