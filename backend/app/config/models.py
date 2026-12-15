"""主模型、文本向量化和备用视觉模型配置。"""

from functools import lru_cache

from pydantic import Field, SecretStr

from app.config.base import ConfigBase


class ChatModelSettings(ConfigBase):
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"
    DEEPSEEK_FILES_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_PDF_TIMEOUT_SECONDS: float = Field(default=120, gt=0)


class EmbeddingSettings(ConfigBase):
    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = ""
    QWEN_EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"
    QWEN_EMBEDDING_TIMEOUT_SECONDS: float = Field(default=30, gt=0)


class VLMSettings(ConfigBase):
    VLM_BASE_URL: str = "https://api.deepseek.com/v1"
    VLM_MODEL: str = "deepseek-flash"
    VLM_API_KEY: SecretStr = SecretStr("")
    VLM_TIMEOUT_SECONDS: float = Field(default=40, gt=0)


@lru_cache()
def get_chat_model_settings() -> ChatModelSettings:
    return ChatModelSettings()


@lru_cache()
def get_embedding_settings() -> EmbeddingSettings:
    return EmbeddingSettings()


@lru_cache()
def get_vlm_settings() -> VLMSettings:
    return VLMSettings()
