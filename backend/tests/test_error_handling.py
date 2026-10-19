"""错误处理测试：领域异常 → HTTP 响应的映射。

不碰数据库、不碰 LLM，只验证"抛什么异常 → 客户端收到什么"。

运行：
    python -m pytest tests/test_error_handling.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import (
    DuplicateError,
    KnowAgentError,
    LLMError,
    LLMOutputError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from app.main import knowagent_error_handler, unhandled_error_handler


# ---------- 一个只用来抛异常的最小 app ----------

def make_client(exc: Exception) -> TestClient:
    """造一个端点，它只做一件事：抛出给定的异常。

    用独立的 app 而非真实的 app.main，是为了不牵扯数据库和路由依赖 ——
    这里要测的只有 handler 本身。handler 函数直接从 main 复用，
    保证测的是生产代码而不是副本。
    """
    app = FastAPI()
    app.add_exception_handler(KnowAgentError, knowagent_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.get("/boom")
    def boom():
        raise exc

    # raise_server_exceptions=False：让兜底 handler 真的跑起来，
    # 否则 TestClient 会把异常原样抛给测试，测不到 500 响应体。
    return TestClient(app, raise_server_exceptions=False)


# ---------- 状态码映射 ----------

@pytest.mark.parametrize(
    "exc, expected_status, expected_code",
    [
        (ValidationError("文件为空"), 400, "VALIDATION_ERROR"),
        (NotFoundError("source 不存在"), 404, "NOT_FOUND"),
        (LLMOutputError("解析结果为空"), 422, "LLM_OUTPUT_ERROR"),
        (StorageError("文件存储失败"), 500, "STORAGE_ERROR"),
        (LLMError("DeepSeek 超时"), 502, "LLM_ERROR"),
    ],
)
def test_domain_exception_maps_to_status_and_code(exc, expected_status, expected_code):
    """每种领域异常都要落到约定的状态码，error_code 原样透出给前端。"""
    resp = make_client(exc).get("/boom")

    assert resp.status_code == expected_status
    body = resp.json()
    assert body["success"] is False
    assert body["error_code"] == expected_code
    assert body["message"] == exc.message


def test_duplicate_error_carries_existing_filename():
    """409 要带上重复的是哪个文件，否则前端只能提示一句干巴巴的"已存在"。"""
    resp = make_client(
        DuplicateError("文件内容已存在（已有文件: 旧的.md）", existing_filename="旧的.md")
    ).get("/boom")

    assert resp.status_code == 409
    body = resp.json()
    assert body["error_code"] == "FILE_DUPLICATE"
    assert body["existing_filename"] == "旧的.md"


def test_unknown_domain_exception_falls_back_to_500():
    """新增的异常子类忘了进映射表时，兜底 500 而不是 KeyError 变成一个难查的错。"""

    class 未进表的错误(KnowAgentError):
        code = "SOMETHING_NEW"

    resp = make_client(未进表的错误("没登记过")).get("/boom")

    assert resp.status_code == 500
    assert resp.json()["error_code"] == "SOMETHING_NEW"


# ---------- 兜底 handler ----------

def test_unexpected_exception_hides_internal_detail():
    """非领域异常不能把内部信息漏给客户端 —— 磁盘路径、SQL、堆栈都不行。"""
    resp = make_client(
        RuntimeError("psycopg2 连接失败 host=10.0.0.5 password=hunter2")
    ).get("/boom")

    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "INTERNAL_ERROR"
    assert body["message"] == "服务器内部错误"
    # 原始异常文本一个字都不能出现在响应里
    assert "psycopg2" not in resp.text
    assert "hunter2" not in resp.text


def test_unexpected_exception_is_logged_with_traceback(caplog):
    """响应里不留细节，那日志里必须留 —— 否则线上出事无从下手。"""
    import logging

    with caplog.at_level(logging.ERROR):
        make_client(RuntimeError("数据库断了")).get("/boom")

    assert "数据库断了" in caplog.text
    assert "Traceback" in caplog.text
