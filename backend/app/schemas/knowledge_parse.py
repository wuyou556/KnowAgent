from pydantic import BaseModel, Field
from typing import List, Optional

# 知识点入库 schema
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