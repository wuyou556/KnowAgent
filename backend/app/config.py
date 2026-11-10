from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from pathlib import Path


# 项目根目录（backend/）
BASE_DIR = Path(__file__).parent


class Settings(BaseSettings):
    """应用配置"""

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )

    # 应用基础配置
    APP_NAME: str = "LearnAgent"
    DEBUG: bool = True

    # 数据库配置
    DATABASE_URL: str = "postgresql+psycopg://knowagent:knowagent123@localhost:5432/knowagent"

    # DeepSeek API 配置
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"

    # Agent 配置
    AGENT_MODEL: str = "deepseek-flash"
    AGENT_TEMPERATURE: float = 0.4
    AGENT_MAX_TOOL_CALLS: int = 8   # 单轮任务最大工具调用次数

    # Qwen
    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = ""
    QWEN_EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"

    # 本地存储配置（绝对路径）
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()