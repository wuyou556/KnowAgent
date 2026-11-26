import uuid
from datetime import datetime, timezone
from sqlalchemy import text, Column, Index, String, Text, Integer, SmallInteger, ForeignKey, ForeignKeyConstraint, CheckConstraint, UniqueConstraint, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID, JSONB
from pgvector.sqlalchemy import Vector
from app.database import Base


class KnowledgeSource(Base):
    """知识来源表"""
    __tablename__ = "knowledge_sources"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    source_type = Column(String(30), nullable=False)  # markdown, mcp, manual
    content_hash = Column(String(64), nullable=False)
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
        UniqueConstraint("user_id", "content_hash", name="uq_source_user_hash"),
        UniqueConstraint("user_id", "id", name="uq_source_user_id"),
    )


class Category(Base):
    """知识分类表。"""
    __tablename__ = "categories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_category_user_id"),
        Index("uq_category_user_normalized_title", "user_id", text("lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g'))"), unique=True),
    )


class KnowledgePoint(Base):
    """知识点表。"""
    __tablename__ = "knowledge_points"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id = Column(UUID(as_uuid=True), nullable=True)
    category_id = Column(UUID(as_uuid=True), nullable=False)
    title = Column(String(200), nullable=False)
    full_title = Column(String(500), nullable=False)
    content = Column(Text, nullable=False)
    content_titles = Column(JSONB(none_as_null=True), nullable=True)
    object_key = Column(String(500), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        Index("idx_knowledge_point_category_id", "category_id"),
        ForeignKeyConstraint(["user_id", "category_id"], ["categories.user_id", "categories.id"], ondelete="CASCADE", name="fk_point_user_category"),
        ForeignKeyConstraint(["user_id", "source_id"], ["knowledge_sources.user_id", "knowledge_sources.id"], name="fk_point_user_source"),
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    knowledge_point_id = Column(
        UUID(as_uuid=True),
        ForeignKey("knowledge_points.id", ondelete="CASCADE"),
        nullable=False,
    )
    chapter_title = Column(String(500), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    chunk_count = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    token_count = Column(Integer, nullable=False)
    overlap_tokens = Column(Integer, nullable=False, default=0)
    content_hash = Column(String(64), nullable=False)
    embedding = Column(Vector(1024), nullable=True)
    embedding_model = Column(String(200), nullable=True)
    embedding_status = Column(String(20), nullable=False, default="pending_embedding", server_default="pending_embedding")
    embedding_error = Column(Text, nullable=True)
    embedding_retry_count = Column(SmallInteger, nullable=False, default=0, server_default="0")
    embedding_started_at = Column(TIMESTAMP(timezone=True), nullable=True)
    embedding_completed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    embedding_claim_id = Column(UUID(as_uuid=True), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("idx_chunk_embedding_pending", "embedding_status", "created_at", "id"),
        CheckConstraint("embedding_status IN ('pending_embedding', 'embedding', 'completed', 'failed')", name="ck_chunk_embedding_status"),
        CheckConstraint("embedding_retry_count >= 0", name="ck_chunk_embedding_retry_count"),
        UniqueConstraint(
            "knowledge_point_id",
            "chunk_index",
            name="uq_knowledge_chunk_point_index",
        ),
    )
