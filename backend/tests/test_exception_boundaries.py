"""领域异常与技术异常的边界测试。"""
import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.api.v1.upload_validation import validate_upload
from app.exceptions import ConflictError, KnowAgentError, NotFoundError
from app.services.knowledge_service import KnowledgeService, LocalFileStorage
from app.worker import parse as worker


def test_业务异常不包含技术异常():
    assert isinstance(ConflictError("状态冲突"), KnowAgentError)
    assert isinstance(NotFoundError("资源不存在"), KnowAgentError)
    assert not isinstance(FileNotFoundError(), KnowAgentError)
    assert not isinstance(ValueError(), KnowAgentError)


def test_物理文件缺失保留原生异常(tmp_path):
    storage = LocalFileStorage(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        asyncio.run(storage.read("不存在.md"))


def test_文件编码错误保留原生异常():
    service = KnowledgeService.__new__(KnowledgeService)
    with pytest.raises(UnicodeDecodeError):
        service._validate_encoding(b"\xff")
    response = validate_upload(service, "文件.md", b"\xff")
    assert response.status_code == 400
    assert "文件编码错误" in response.body.decode("utf-8")


def test_未知数据库约束错误原样传播(tmp_path):
    service = KnowledgeService.__new__(KnowledgeService)
    service.user_id = uuid4()
    service.storage = LocalFileStorage(str(tmp_path))
    original = IntegrityError("语句", {}, RuntimeError("约束失败"))
    def persist(source):
        raise original
    service._persist_source = persist
    service._find_by_hash = lambda content_hash: None
    with pytest.raises(IntegrityError) as caught:
        asyncio.run(service.upload_markdown("文件.md", b"content"))
    assert caught.value is original
    assert not list(tmp_path.rglob("*.md"))


@pytest.mark.parametrize("error,retryable", [
    (FileNotFoundError("私密路径"), False),
    (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "失败"), False),
    (RuntimeError("私密上游信息"), True),
])
def test_解析边界决定重试并隐藏技术细节(monkeypatch, error, retryable):
    source = SimpleNamespace(id=uuid4(), name="文件.md")
    saved = []
    monkeypatch.setattr(worker, "claim_next_source", lambda db: source)
    monkeypatch.setattr(worker, "mark_source_failed", lambda db, source_id, message, retryable: saved.append((message, retryable)))
    class Parser:
        def __init__(self, *args, **kwargs):
            pass
        async def parse(self, source):
            raise error
    monkeypatch.setattr(worker, "ParseService", Parser)
    assert asyncio.run(worker.process_once(object()))
    assert saved[0][1] is retryable
    assert "私密" not in saved[0][0]
