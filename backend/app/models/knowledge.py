import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, Index, String, Text, Integer, SmallInteger, ForeignKey, CheckConstraint, UniqueConstraint, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID, JSONB
from pgvector.sqlalchemy import Vector
from app.database import Base


class KnowledgeSource(Base):
    """知识来源表"""
    __tablename__ = "knowledge_sources"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    source_type = Column(String(30), nullable=False)  # markdown, mcp, manual
    content_hash = Column(String(64), unique=True, nullable=False)
    object_key = Column(String(500), nullable=False)  # 对象存储路径
    file_size = Column(Integer, nullable=False)  # 文件大小（字节）
    parse_status = Column(String(20), nullable=False, default="pending") # pending / parsing / awaiting_confirm / confirmed / rejected / failed 
    retry_count = Column(SmallInteger, nullable=False, default=0)  
    parse_error = Column(Text, nullable=True)
    parsed_result = Column(JSONB, nullable=True)  # LLM 拆分结果草稿，确认入库后置空
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    parse_started_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_source_parse_status", "parse_status", "created_at"),
    )
    

class KnowledgePoint(Base):
    """知识点表（三层树形结构）"""
    __tablename__ = "knowledge_points"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False)
    parent_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    full_title = Column(String(500), unique=True, nullable=False)
    level = Column(SmallInteger, nullable=False)  # 1=major, 2=sub, 3=content
    content = Column(Text, nullable=True)  # 仅 level=3 有内容
    embedding = Column(Vector(1024), nullable=True)  # 知识点向量，NULL 表示未向量化
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class KnowledgePointPrerequisite(Base):
    """知识点前置依赖表"""
    __tablename__ = "knowledge_point_prerequisites"

    knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True)
    prerequisite_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint("knowledge_point_id != prerequisite_id", name="no_self_reference"),
    )


class UserKnowledgeState(Base):
    """用户知识掌握状态表"""
    __tablename__ = "user_knowledge_states"

    knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True)
    mastery_level = Column(SmallInteger, nullable=False, default=0)  # 0-100
    last_reviewed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    next_review_at = Column(TIMESTAMP(timezone=True), nullable=True)
    review_count = Column(Integer, nullable=False, default=0)
    correct_count = Column(Integer, nullable=False, default=0)
    wrong_count = Column(Integer, nullable=False, default=0)
    weak_points = Column(JSONB, nullable=True)  # 薄弱点记录
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class ReviewSession(Base):
    """复习会话表"""
    __tablename__ = "review_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False)
    current_knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(20), nullable=False)  # in_progress, completed, abandoned
    started_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    ended_at = Column(TIMESTAMP(timezone=True), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class ReviewRecord(Base):
    """复习问答记录表"""
    __tablename__ = "review_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("review_sessions.id", ondelete="CASCADE"), nullable=False)
    knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="CASCADE"), nullable=False)
    question = Column(Text, nullable=False)
    user_answer = Column(Text, nullable=False)
    score = Column(SmallInteger, nullable=False)  # 0-100
    covered_points = Column(JSONB, nullable=True)  # 已掌握的知识点
    missing_points = Column(JSONB, nullable=True)  # 遗漏的知识点
    weak_points = Column(JSONB, nullable=True)  # 薄弱的知识点
    evaluation = Column(Text, nullable=True)  # LLM 评估结果
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class KnowledgeSupplement(Base):
    """MCP 外部知识补充表"""
    __tablename__ = "knowledge_supplements"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    knowledge_point_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True)
    query = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    source_url = Column(Text, nullable=True)
    source_title = Column(String(500), nullable=True)
    status = Column(String(20), nullable=False)  # pending, reviewed, integrated
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
