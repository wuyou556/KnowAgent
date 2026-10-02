from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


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
    DATABASE_URL: str = "postgresql://knowagent:knowagent123@localhost:5432/knowagent"

    # DeepSeek API 配置
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()