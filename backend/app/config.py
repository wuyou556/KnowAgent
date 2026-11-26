from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from urllib.parse import urlsplit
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
    AUTH_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    AUTH_COOKIE_SECURE: bool = False
    AUTH_TRUSTED_PROXY_IPS: str = ""

    # 系统 Skill 目录与可跨进程共享的不可变版本快照目录
    SKILLS_DIR: str = str(BASE_DIR.parent / "skills")
    SKILLS_SNAPSHOT_DIR: str = str(BASE_DIR.parent / "skill_snapshots")

    # 数据库配置
    DATABASE_URL: str = "postgresql+psycopg://knowagent:knowagent123@localhost:5432/knowagent_multi"

    # DeepSeek API 配置
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"

    # Agent 配置
    AGENT_MODEL: str = "deepseek-flash"
    AGENT_TEMPERATURE: float = 0.4
    AGENT_MAX_TOOL_CALLS: int = 8   # 单轮任务最大工具调用次数
    # psycopg URI，与 SQLAlchemy 的 DATABASE_URL 分开配置
    AGENT_CHECKPOINT_DATABASE_URL: str = "postgresql://knowagent:knowagent123@localhost:5432/knowagent_multi"
    AGENT_CHECKPOINT_CONNECT_TIMEOUT: int = Field(default=5, gt=0)

    @field_validator("AGENT_CHECKPOINT_DATABASE_URL")
    @classmethod
    def validate_checkpoint_database_url(cls, value: str) -> str:
        value = value.strip()
        if urlsplit(value).scheme not in {"postgresql", "postgres"}:
            raise ValueError("AGENT_CHECKPOINT_DATABASE_URL 必须使用 postgresql:// 或 postgres:// URI")
        return value

    # Qwen
    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = ""
    QWEN_EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"

    # 本地存储配置（绝对路径）
    UPLOAD_DIR: str = str(BASE_DIR / "uploads_multi")


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()