# ==================== 1. 导入依赖 ====================

import pytest
import hashlib

from uuid import UUID
from unittest.mock import MagicMock, AsyncMock

from langgraph.checkpoint.memory import InMemorySaver

import app.workflows.knowledge_import.graph as graph_module

from app.workflows.knowledge_import.graph import build_knowledge_import_graph
from app.workflows.knowledge_import.schemas.common import (
    KnowledgeImportInput,
    ImportSourceStatus,
    ImportSourceType,
)


# ==================== 2. 测试 Graph 主流程 ====================

@pytest.mark.asyncio
async def test_build_knowledge_import_graph(monkeypatch):

    # ---------- 2.1 Mock 数据库 ----------

    # 创建模拟数据库 Session
    db = MagicMock()

    # 模拟 Session 上下文管理器行为：
    # with SessionLocal() as db:
    db.__enter__.return_value = db
    db.__exit__.return_value = False

    # 模拟数据库查询返回的附件消息
    fake_message = MagicMock()
    raw = b"# Test Knowledge Point\nThis is test content."
    fake_message.attachments = [{"attachment_id": str(UUID("44444444-4444-4444-4444-444444444444")), "filename": "test.md", "source_type": "markdown", "object_key": "test/test.md", "size": len(raw), "content_hash": hashlib.sha256(raw).hexdigest()}]

    # 配置查询结果：
    # db.execute(...).scalar_one_or_none() 返回 fake_message
    db.execute.return_value.scalar_one_or_none.return_value = fake_message

    # 替换 Graph 模块实际使用的 SessionLocal
    # 使 SessionLocal() 返回上面创建的模拟数据库 Session
    monkeypatch.setattr(
        graph_module,
        "SessionLocal",
        lambda: db,
    )

    # ---------- 2.2 Mock 文件存储 ----------

    # 模拟异步文件读取方法
    # await fake_read(...) 将返回指定的 Markdown 字节内容
    fake_read = AsyncMock(
        return_value=b"# Test Knowledge Point\nThis is test content."
    )

    # 创建模拟文件存储对象，并设置其异步 read 方法
    fake_storage = MagicMock()
    fake_storage.read = fake_read

    # 替换 Graph 模块实际使用的 LocalFileStorage
    # 无论构造函数接收什么参数，都返回模拟文件存储对象
    monkeypatch.setattr(
        graph_module,
        "LocalFileStorage",
        lambda *_args, **_kwargs: fake_storage,
    )

    # ---------- 2.3 构造 Workflow 输入 ----------

    # 构造本次知识导入任务的输入参数
    request = KnowledgeImportInput(
        user_id=UUID("11111111-1111-1111-1111-111111111111"),
        session_id=UUID("22222222-2222-2222-2222-222222222222"),
        source_message_id=UUID("33333333-3333-3333-3333-333333333333"),
        source_type=ImportSourceType.MARKDOWN,
    )

    # 初始化 Graph State
    initial_state = {
        "input": request,
    }

    # ---------- 2.4 构建 Graph ----------

    # 使用内存 Checkpointer 保存 Graph 执行状态
    # 测试不需要连接 PostgreSQL
    checkpointer = InMemorySaver()

    # 构建知识导入 Graph
    graph = build_knowledge_import_graph(
        checkpointer=checkpointer,
    )

    # ---------- 2.5 执行 Graph ----------

    # 异步执行 Graph，并指定 checkpoint thread_id
    result = await graph.ainvoke(
        initial_state,
        config={
            "configurable": {
                "thread_id": "test-thread-001",
            }
        },
    )

    # ---------- 2.6 验证执行结果 ----------

    print(result)

    # 验证 Graph 最终进入等待用户审核状态
    assert result["status"] == ImportSourceStatus.AWAITING_REVIEW

    # 验证文件读取方法被异步调用一次，且参数正确
    fake_read.assert_awaited_once_with("test/test.md")

    # 验证 Graph 确实触发了 interrupt
    assert "__interrupt__" in result
    
    # 验证中断信息中携带的审核状态
    assert result["__interrupt__"][0].value["status"] == "awaiting_review"
