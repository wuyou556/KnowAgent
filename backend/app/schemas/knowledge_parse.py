from pydantic import BaseModel, Field
from typing import List, Optional

# 知识点入库 schema, 即经过build_full_titles处理后的最终形态
class ContentKnowledgePoint(BaseModel):
    """最小知识点（level=3，包含讲解内容）"""
    title: str = Field(..., description="知识点标题")
    full_title: str = Field(..., description="完整路径标题，用于区分同名")
    content: str = Field(..., description="详细讲解内容")
    level: int = Field(3, description="层级固定为3")

class SubKnowledgePoint(BaseModel):
    """子知识点（level=2）"""
    title: str = Field(..., description="子知识点标题")
    full_title: str = Field(..., description="完整路径标题")
    level: int = Field(2, description="层级固定为2")
    children: List[ContentKnowledgePoint] = Field(default_factory=list, description="包含的内容知识点")

class MajorKnowledgePoint(BaseModel):
    """大知识点（level=1）"""
    title: str = Field(..., description="大知识点标题")
    full_title: str = Field(..., description="完整路径标题")
    level: int = Field(1, description="层级固定为1")
    children: List[SubKnowledgePoint] = Field(default_factory=list, description="包含的子知识点")

class ParsedKnowledge(BaseModel):
    """解析结果的完整结构"""
    major_points: List[MajorKnowledgePoint] = Field(..., description="顶层大知识点列表")

# LLM 输出 schema
class LLM_ContentKnowledgePoint(BaseModel):
    """最小知识点（level=3，包含讲解内容）"""
    title: str = Field(..., description="知识点标题")
    content: str = Field(..., description="详细讲解内容")

class LLM_SubKnowledgePoint(BaseModel):
    """子知识点（level=2）"""
    title: str = Field(..., description="子知识点标题")
    children: List[LLM_ContentKnowledgePoint] = Field(default_factory=list, description="包含的内容知识点")

class LLM_MajorKnowledgePoint(BaseModel):
    """大知识点（level=1）"""
    title: str = Field(..., description="大知识点标题")
    children: List[LLM_SubKnowledgePoint] = Field(default_factory=list, description="包含的子知识点")

class LLM_ParsedKnowledge(BaseModel):
    """解析结果的完整结构"""
    major_points: List[LLM_MajorKnowledgePoint] = Field(..., description="顶层大知识点列表")


def build_full_titles(raw: LLM_ParsedKnowledge) -> ParsedKnowledge:
    """titles-only 三层树 → 补全 full_title 的树。

    raw 需满足：L1/L2 有 .title / .children，L3 有 .title / .content。
    LLM 输出和 confirm 请求体都满足。
    """
    major_points = []
    for major in raw.major_points:
        sub_points = []
        for sub in major.children:
            sub_full = f"{major.title}/{sub.title}"
            content_points = [
                ContentKnowledgePoint(
                    title=c.title,
                    full_title=f"{sub_full}/{c.title}",
                    level=3,
                    content=c.content,
                )
                for c in sub.children
            ]
            sub_points.append(
                SubKnowledgePoint(
                    title=sub.title,
                    full_title=sub_full,
                    level=2,
                    children=content_points,
                )
            )
        major_points.append(
            MajorKnowledgePoint(
                title=major.title,
                full_title=major.title,
                level=1,
                children=sub_points,
            )
        )
    return ParsedKnowledge(major_points=major_points)