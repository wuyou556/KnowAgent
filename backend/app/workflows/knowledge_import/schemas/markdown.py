"""模型输出的行号整理方案。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PointPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_line: int = Field(ge=1, strict=True)
    category: Literal["existing", "new", "pending"]
    category_id: UUID | None = None
    new_category: str | None = Field(default=None, min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    number_prefix: str | None = Field(default=None, min_length=1, max_length=24)

    @model_validator(mode="after")
    def check_fields(self):
        if (self.category == "existing") != (self.category_id is not None):
            raise ValueError("复用已有分类时必须提供分类 ID")
        if (self.category == "new") != (self.new_category is not None):
            raise ValueError("提议新分类时必须提供分类名称")
        if self.title is not None and self.number_prefix is not None:
            raise ValueError("补充标题与规范原标题序号不能同时使用")
        return self


class MarkdownOrganizationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[PointPlan] = Field(min_length=1)
