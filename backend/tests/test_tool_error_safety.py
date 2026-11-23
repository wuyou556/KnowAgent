"""工具执行异常的脱敏、重试和取消行为。"""

import asyncio
import logging

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.exc import OperationalError

from app.agent.graph import build_graph
from app.exceptions import LLMError, NotFoundError, ValidationError as BusinessValidationError
from app.tools.executor import ToolExecutor
from app.tools.knowledge.tools import register_knowledge_tools
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from app.tools.user_memory.tools import register_user_memory_tools
from tests.agent_fakes import make_llm


class 参数(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str

    @field_validator("text")
    @classmethod
    def 验证文本(cls, value):
        if value == "敏感输入":
            raise ValueError(f"不能使用 {value}")
        return value


def 创建执行器(函数, **配置):
    registry = ToolRegistry()
    registry.register(ToolSpec(name="示例", description="示例", args_schema=参数, executor=函数, **配置))
    return ToolExecutor(registry, backoff_base=0)


def test_参数校验隐藏输入及自定义消息():
    calls = []
    executor = 创建执行器(lambda args: calls.append(args))
    for data in ({"text": "敏感输入"}, {"text": "合法", "秘密字段": "私密"}):
        result = asyncio.run(executor.execute("示例", data))
        assert not result.ok
        assert "参数校验失败" in result.error
        assert all(secret not in result.error for secret in ("敏感输入", "秘密字段", "私密"))
    assert not calls


def test_数据库异常隐藏细节并记录堆栈(caplog):
    def 失败(args):
        raise OperationalError("SELECT 秘密", {"密码": "私密"}, RuntimeError("数据库故障"))

    with caplog.at_level(logging.ERROR, logger="app.tools.executor"):
        result = asyncio.run(创建执行器(失败).execute("示例", {"text": "值"}))
    assert not result.ok
    assert result.error == "工具暂时不可用，请稍后重试。"
    assert "秘密" not in result.error and "私密" not in result.error
    assert any(record.exc_info and "未预期异常" in record.message for record in caplog.records)


@pytest.mark.parametrize("error,expected", [
    (NotFoundError("内部路径或私密标识"), "请求的资源不存在。"),
    (BusinessValidationError("私密参数"), "请求不符合业务要求，请检查参数或资源状态。"),
    (LLMError("私密上游信息"), "工具业务处理失败，请稍后重试。"),
])
def test_业务错误采用固定安全文案(error, expected):
    def 失败(args):
        raise error
    result = asyncio.run(创建执行器(失败).execute("示例", {"text": "值"}))
    assert not result.ok
    assert result.error == expected
    assert "私密" not in result.error


def test_超时默认不重试():
    calls = []
    async def 过慢(args):
        calls.append(1)
        await asyncio.sleep(1)
    result = asyncio.run(创建执行器(过慢, timeout=0.001).execute("示例", {"text": "值"}))
    assert result.error == "工具执行超时，请稍后重试。"
    assert len(calls) == 1


def test_取消信号向上传播且不重试():
    async def 验证():
        calls = []
        started = asyncio.Event()
        async def 等待(args):
            calls.append(1)
            started.set()
            await asyncio.Event().wait()
        task = asyncio.create_task(创建执行器(等待, retryable=True).execute("示例", {"text": "值"}))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(calls) == 1
    asyncio.run(验证())


def test_记忆工具数据库故障不是空记忆(monkeypatch):
    class 会话:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def execute(self, *args):
            raise OperationalError("SELECT 秘密", {}, RuntimeError("私密"))
    monkeypatch.setattr("app.tools.user_memory.tools.SessionLocal", 会话)
    registry = ToolRegistry()
    register_user_memory_tools(registry)
    executor = ToolExecutor(registry)
    for name, args in [("get_user_context", {}), ("get_user_context_category", {"category_name": "learning_habit"})]:
        result = asyncio.run(executor.execute(name, args))
        assert not result.ok
        assert result.error == "工具暂时不可用，请稍后重试。"
        assert not result.content


def test_知识和记忆工具均可注册():
    registry = ToolRegistry()
    register_knowledge_tools(registry)
    register_user_memory_tools(registry)
    assert set(registry.names()) == {
        "get_knowledge_content", "get_knowledge_outline", "search_knowledge_points", "retrieve_knowledge",
        "get_user_context", "get_user_context_category",
    }


def test_图向模型返回安全的工具错误():
    def 失败(args):
        raise RuntimeError("私密错误")
    executor = 创建执行器(失败)
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "示例", "args": {"text": "值"}, "id": "c1"}]),
        AIMessage(content="完成"),
    ])
    state = asyncio.run(build_graph(llm, executor._registry).ainvoke({
        "messages": [HumanMessage("你好")], "session_id": "s1",
    }))
    message = next(m for m in state["messages"] if isinstance(m, ToolMessage))
    assert message.status == "error"
    assert "工具暂时不可用" in message.content
    assert "私密错误" not in message.content


def test_可重试工具在超时后按上限重试():
    calls = []

    async def 过慢(args):
        calls.append(1)
        await asyncio.sleep(1)

    result = asyncio.run(
        创建执行器(过慢, timeout=0.001, retryable=True).execute("示例", {"text": "值"})
    )
    assert result.error == "工具执行超时，请稍后重试。"
    assert len(calls) == 3


def test_非预期异常即使开启重试也不重试():
    calls = []

    def 失败(args):
        calls.append(1)
        raise RuntimeError("私密错误")

    result = asyncio.run(创建执行器(失败, retryable=True).execute("示例", {"text": "值"}))
    assert result.error == "工具暂时不可用，请稍后重试。"
    assert len(calls) == 1
