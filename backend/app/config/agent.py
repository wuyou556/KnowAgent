"""Agent 和检查点配置。"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.config.base import ConfigBase


class AgentSettings(ConfigBase):
    SKILLS_DIR: str = str(Path(__file__).resolve().parent.parent.parent / "skills")
    AGENT_MODEL: str = "deepseek-flash"
    AGENT_TEMPERATURE: float = 0.4
    AGENT_MAX_TOOL_CALLS: int = 8
    AGENT_MAX_PDF_PAGES: int = Field(default=20, ge=1, le=20)


class CheckpointSettings(ConfigBase):
    AGENT_CHECKPOINT_DATABASE_URL: str = "postgresql://knowagent:knowagent123@localhost:5432/knowagent"
    AGENT_CHECKPOINT_CONNECT_TIMEOUT: int = Field(default=5, gt=0)

    @field_validator("AGENT_CHECKPOINT_DATABASE_URL")
    @classmethod
    def validate_checkpoint_database_url(cls, value: str) -> str:
        value = value.strip()
        if urlsplit(value).scheme not in {"postgresql", "postgres"}:
            raise ValueError("AGENT_CHECKPOINT_DATABASE_URL 必须使用 postgresql:// 或 postgres:// URI")
        return value


@lru_cache()
def get_agent_settings() -> AgentSettings:
    return AgentSettings()


@lru_cache()
def get_checkpoint_settings() -> CheckpointSettings:
    return CheckpointSettings()
