"""统一构建模型客户端，供正式服务和真实接口联调共用。"""
from urllib.parse import urlsplit

from langchain_openai import ChatOpenAI

from .config import Settings


def create_model(settings: Settings) -> ChatOpenAI:
    # ChatOpenAI 不保留 DeepSeek 专用的 reasoning_content，思考模式下续接工具结果会被拒绝。
    # 仅对官方端点禁用思考，兼容人机恢复后的合成工具消息；不给其他供应商附加私有参数。
    extra = {"thinking": {"type": "disabled"}} if urlsplit(settings.model_base_url).hostname == "api.deepseek.com" else None
    # 不自动重试模型调用，防止网络或限流异常造成重复消耗；输出预算由配置统一控制。
    return ChatOpenAI(model=settings.model_name, base_url=settings.model_base_url,
                      api_key=settings.model_api_key.get_secret_value(), streaming=True, stream_usage=True,
                      max_tokens=settings.max_output_tokens, timeout=settings.provider_timeout_seconds,
                      max_retries=0, extra_body=extra)
