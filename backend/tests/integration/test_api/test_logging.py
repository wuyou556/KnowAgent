"""验证终端、普通文件和错误文件接收预期记录。"""

import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.logging import RequestLoggingMiddleware, application_logging
from app.main import unhandled_error_handler


def read_records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_logging_outputs_and_request_correlation(tmp_path, capsys):
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/items/{item_id}")
    def broken_route(item_id: str):
        logging.getLogger("httpcore.connection").info("连接明细")
        raise RuntimeError("数据库连接中断")

    with application_logging(tmp_path), TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/items/私密标识", params={"token": "私密查询参数"})
        assert response.status_code == 500
        assert response.json()["error_code"] == "INTERNAL_ERROR"

        try:
            raise ValueError("附件内容不应出现在日志")
        except ValueError:
            logging.getLogger("app.agent.service").exception("图文模型调用失败", extra={"hide_exception_message": True})

    terminal = capsys.readouterr().err
    normal = read_records(tmp_path / "app.log")
    errors = read_records(tmp_path / "error.log")
    assert len(normal) == 1
    assert normal[0]["path"] == "/items/{item_id}"
    assert normal[0]["status_code"] == 500
    assert normal[0]["duration_ms"] >= 0
    assert "traceback" not in normal[0]
    assert len(errors) == 2
    assert errors[0]["request_id"] == normal[0]["request_id"]
    assert errors[0]["exception_type"] == "RuntimeError"
    assert "数据库连接中断" in errors[0]["traceback"]
    assert "broken_route" in errors[0]["traceback"]
    assert "ValueError" in errors[1]["traceback"]
    assert "附件内容不应出现在日志" not in errors[1]["traceback"]
    assert "GET /items/{item_id} 500" in terminal
    for hidden in ("Traceback", "数据库连接中断", "私密标识", "私密查询参数", "/health", "连接明细"):
        assert hidden not in terminal
