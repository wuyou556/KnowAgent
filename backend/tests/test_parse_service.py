"""ParseService 测试：数据库用真的，LLM 和文件存储用假的。

运行：
    .venv/Scripts/python.exe -m pytest tests/test_parse_service.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from uuid import uuid4

import pytest

from app.database import SessionLocal
from app.exceptions import LLMError, LLMOutputError, NotFoundError
from app.models.knowledge import KnowledgeSource
from app.schemas.knowledge_parse import (
    ContentKnowledgePoint,
    MajorKnowledgePoint,
    ParsedKnowledge,
    SubKnowledgePoint,
)
from app.services.llm_parse_service import ParseService


# ---------- 假依赖 ----------

class FakeStorage:
    """替代 LocalFileStorage：返回预设的 bytes，或抛出预设的异常。"""

    def __init__(self, content: bytes = b"", error: Exception | None = None):
        self.content = content
        self.error = error
        self.requested_key: str | None = None

    async def read(self, object_key: str) -> bytes:
        self.requested_key = object_key
        if self.error is not None:
            raise self.error
        return self.content


class FakeParser:
    """替代 KnowledgeParser：记录收到的文本，返回预设结果或抛异常。"""

    def __init__(self, result: ParsedKnowledge | None = None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.received: str | None = None

    async def parse_markdown(self, markdown_content: str) -> ParsedKnowledge:
        self.received = markdown_content
        if self.error is not None:
            raise self.error
        return self.result


def make_parsed(title: str = "作用域") -> ParsedKnowledge:
    """一棵最小的三层树：1 个 L1 → 1 个 L2 → 1 个 L3。"""
    return ParsedKnowledge(
        major_points=[
            MajorKnowledgePoint(
                title=title,
                full_title=title,
                level=1,
                children=[
                    SubKnowledgePoint(
                        title="闭包",
                        full_title=f"{title}/闭包",
                        level=2,
                        children=[
                            ContentKnowledgePoint(
                                title="闭包的定义与示例",
                                full_title=f"{title}/闭包/闭包的定义与示例",
                                level=3,
                                content="内层函数访问外层函数作用域",
                            )
                        ],
                    )
                ],
            )
        ]
    )


# ---------- fixture ----------

@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def source(db):
    """插一条 parsing 状态的 source，测试结束删掉。content_hash 有 UNIQUE，用随机值。"""
    src = KnowledgeSource(
        name="test.md",
        source_type="markdown",
        content_hash=uuid4().hex * 2,  # 64 位
        object_key="2026/10/15/test.md",
        file_size=123,
        parse_status="parsing",
        retry_count=0,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    try:
        yield src
    finally:
        db.rollback()
        db.delete(db.get(KnowledgeSource, src.id))
        db.commit()


# ---------- 用例 ----------

def test_parse_saves_draft_and_sets_awaiting_confirm(db, source):
    """正常路径：草稿写进 parsed_result，状态变 awaiting_confirm。"""
    service = ParseService(
        db,
        parser=FakeParser(result=make_parsed()),
        storage=FakeStorage(content="# 作用域".encode("utf-8")),
    )

    asyncio.run(service.parse(source))

    db.expire_all()
    saved = db.get(KnowledgeSource, source.id)
    assert saved.parse_status == "awaiting_confirm"
    assert saved.parse_error is None
    assert saved.parsed_result["major_points"][0]["title"] == "作用域"
    assert saved.parsed_result["major_points"][0]["children"][0]["full_title"] == "作用域/闭包"


def test_parse_decodes_utf8_before_calling_llm(db, source):
    """str(bytes) 回归测试：LLM 必须收到原文，不能是 b'...' 的字符串形式。"""
    text = "# 作用域\n\n闭包是什么"
    parser = FakeParser(result=make_parsed())
    service = ParseService(db, parser=parser, storage=FakeStorage(content=text.encode("utf-8")))

    asyncio.run(service.parse(source))

    assert parser.received == text


def test_parse_reads_the_sources_object_key(db, source):
    """service 必须按 source.object_key 去取文件。"""
    storage = FakeStorage(content=b"# x")
    service = ParseService(db, parser=FakeParser(result=make_parsed()), storage=storage)

    asyncio.run(service.parse(source))

    assert storage.requested_key == source.object_key


def test_parse_wraps_llm_failure_as_retryable(db, source):
    """LLM 出错：包成 LLMError（retryable=True）抛给 worker，状态不动，不留半份草稿。"""
    service = ParseService(
        db,
        parser=FakeParser(error=RuntimeError("LLM 超时")),
        storage=FakeStorage(content=b"# x"),
    )

    with pytest.raises(LLMError) as exc_info:
        asyncio.run(service.parse(source))

    # worker 靠这个标志决定退回 pending 还是直接终态
    assert exc_info.value.retryable is True
    assert isinstance(exc_info.value.__cause__, RuntimeError)  # 原始异常没丢

    db.expire_all()
    saved = db.get(KnowledgeSource, source.id)
    assert saved.parse_status == "parsing"
    assert saved.parsed_result is None


def test_parse_propagates_missing_file_error(db, source):
    """文件丢了：NotFoundError（retryable=False）不能被吞掉，也不该重试。"""
    service = ParseService(
        db,
        parser=FakeParser(result=make_parsed()),
        storage=FakeStorage(error=NotFoundError("文件不存在")),
    )

    with pytest.raises(NotFoundError) as exc_info:
        asyncio.run(service.parse(source))

    assert exc_info.value.retryable is False

    db.expire_all()
    assert db.get(KnowledgeSource, source.id).parse_status == "parsing"


def test_parse_rejects_empty_result(db, source):
    """LLM 返回空树：LLMOutputError（retryable=False），不能存一份空草稿让用户确认。"""
    service = ParseService(
        db,
        parser=FakeParser(result=ParsedKnowledge(major_points=[])),
        storage=FakeStorage(content=b"# x"),
    )

    with pytest.raises(LLMOutputError) as exc_info:
        asyncio.run(service.parse(source))

    assert exc_info.value.retryable is False

    db.expire_all()
    saved = db.get(KnowledgeSource, source.id)
    assert saved.parse_status == "parsing"
    assert saved.parsed_result is None


def test_parse_wraps_schema_mismatch_as_non_retryable(db, source):
    """LLM 调通了但结构不对：重试会拿到同样垃圾输出，不该重试。"""
    from pydantic import ValidationError as PydanticValidationError

    service = ParseService(
        db,
        parser=FakeParser(error=PydanticValidationError.from_exception_data(
            "LLM_ParsedKnowledge", []
        )),
        storage=FakeStorage(content=b"# x"),
    )

    with pytest.raises(LLMOutputError) as exc_info:
        asyncio.run(service.parse(source))

    assert exc_info.value.retryable is False
