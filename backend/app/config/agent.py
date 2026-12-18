"""Agent 和检查点配置。"""

from functools import lru_cache
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from app.config.base import ConfigBase


class AgentSettings(ConfigBase):
    SKILLS_DIR: str = str(Path(__file__).resolve().parent.parent.parent / "skills")
    AGENT_MODEL: str = "deepseek-flash"
    AGENT_TEMPERATURE: float = 0.4
    AGENT_MAX_TOOL_CALLS: int = 8
    AGENT_MAX_PDF_PAGES: int = Field(default=20, ge=1, le=20)

    AGENT_CONTEXT_KEEP_RECENT_TURNS: int = Field(default=3, ge=0)
    AGENT_CONTEXT_OFFLOAD_THRESHOLD_CHARS: int = Field(default=8_000, gt=0)
    AGENT_CONTEXT_OFFLOAD_PREVIEW_CHARS: int = Field(default=400, gt=0)
    AGENT_CONTEXT_OFFLOAD_READ_MAX_CHARS: int = Field(default=4_000, gt=0)
    AGENT_CONTEXT_INPUT_BUDGET_TOKENS: int = Field(default=64_000, gt=0)
    AGENT_CONTEXT_COMPACT_TRIGGER_RATIO: float = Field(default=0.80, gt=0, lt=1)
    AGENT_CONTEXT_COMPACT_TARGET_RATIO: float = Field(default=0.60, gt=0, lt=1)
    AGENT_CONTEXT_SUMMARY_MAX_TOKENS: int = Field(default=1_200, gt=0)
    AGENT_CONTEXT_SUMMARY_TIMEOUT_SECONDS: float = Field(default=60, gt=0, allow_inf_nan=False)
    AGENT_CONTEXT_SUMMARY_REFERENCE_LIMIT: int = Field(default=8, ge=0)
    AGENT_CONTEXT_IMAGE_ESTIMATE_TOKENS: int = Field(default=4_096, gt=0)
    AGENT_CONTEXT_PDF_ESTIMATE_TOKENS: int = Field(default=16_000, gt=0)

    @model_validator(mode="after")
    def validate_context_ratios(self) -> Self:
        if self.AGENT_CONTEXT_COMPACT_TARGET_RATIO >= self.AGENT_CONTEXT_COMPACT_TRIGGER_RATIO:
            raise ValueError("上下文压缩目标比例必须小于自动触发比例")
        return self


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
