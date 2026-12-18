"""笔记工作区私有工具的参数。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Id = Annotated[str, Field(min_length=1, max_length=16)]
Title = Annotated[str, Field(min_length=1, max_length=200)]
Span = Annotated[str, Field(min_length=1, max_length=160)]


class NoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ReadNote(NoteArgs):
    mode: Literal["catalog", "categories", "search", "blocks"] = Field(description="目录、分类、搜索或读取块")
    offset: int = Field(0, ge=0, description="页起始索引；读取块时为字符偏移")
    point: Id | None = Field(None, description="查看目录或搜索时，可限定一个知识点")
    query: Annotated[str, Field(min_length=1, max_length=100)] | None = Field(None, description="搜索正文或筛选分类名所用的文字")
    ids: list[Id] = Field(default_factory=list, max_length=3, description="读取正文块时提供块 ID")


class InsertCategory(NoteArgs):
    op: Literal["category"] = Field(description="提出新分类")
    title: Title


class InsertPoint(NoteArgs):
    op: Literal["point"] = Field(description="追加一个空知识点，再移动原文块填充")
    title: Title | None = Field(None, description="可省略，然后用原文标题块命名")
    category: Id = Field(description="分类 ID，待定为 c0")


class Placement(NoteArgs):
    point: Id = Field(description="目标知识点 ID")
    after: Id | None = Field(None, description="在该块之后；start 表示置首，省略表示追加")


class InsertBlock(Placement):
    op: Literal["block"] = Field(description="插入简短正文或 H3 至 H6 小标题")
    text: str = Field(min_length=1, max_length=500)


class WriteNote(NoteArgs):
    v: int = Field(ge=0, description="工具返回的当前工作区版本")


class InsertNote(WriteNote):
    ops: list[Annotated[InsertCategory | InsertPoint | InsertBlock, Field(discriminator="op")]] = Field(
        min_length=1, max_length=12,
    )


class DeleteBlock(NoteArgs):
    id: Id
    reason: Literal["duplicate", "noise", "added", "empty"] = Field(description="完全重复、独立页码、此次新增块或空知识点")
    keep: Id | None = Field(None, description="删除重复原文块时，必须指定保留的原文块 ID")


class DeleteNote(WriteNote):
    ops: list[DeleteBlock] = Field(min_length=1, max_length=12)


class UpdatePoint(NoteArgs):
    op: Literal["point"] = Field(description="修改知识点标题或所属分类")
    id: Id
    title: Title | None = None
    category: Id | None = None
    heading: Id | None = Field(None, description="将首个原文标题块提升为知识点标题，与 title 二选一")


class MoveBlocks(Placement):
    op: Literal["move"] = Field(description="移动一个块或同一知识点内的连续块")
    id: Id
    through: Id | None = Field(None, description="连续移动时最后一个块的 ID，包含该块")


class EditBlock(NoteArgs):
    op: Literal["replace"] = Field(description="在普通段落中替换一处明确的 OCR 或格式错误")
    id: Id
    old: Span
    new: Span


class UpdateNote(WriteNote):
    ops: list[Annotated[UpdatePoint | MoveBlocks | EditBlock, Field(discriminator="op")]] = Field(
        min_length=1, max_length=12,
    )
