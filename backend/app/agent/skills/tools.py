"""模型可调用的 Skill 操作参数。"""
from pydantic import BaseModel, ConfigDict, Field


class SkillArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(description="已注册的 Skill 名称")
