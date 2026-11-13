import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from typing import Any

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse, StreamingResponse

from app.agent.service import stream_agent
from app.schemas.chat import ChatRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])
_PUBLIC_EVENTS = frozenset({
    "agent_started", "message_delta", "tool_started", "tool_completed",
    "agent_completed", "agent_error",
})


@router.post(
    "/chat",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE 事件流",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        503: {
            "description": "Agent Graph 未初始化",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
    },
)
async def chat(request: Request, body: ChatRequest):
    graph = getattr(request.app.state, "agent_graph", None)
    if graph is None:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_UNAVAILABLE", "Agent Graph 尚未初始化，请稍后重试"),
        )

    async def event_generator() -> AsyncIterator[str]:
        try:
            # StreamingResponse 监听客户端断开并取消流任务；显式关闭上游生成器。
            async with aclosing(stream_agent(graph, body.session_id, body.message)) as events:
                async for event in events:
                    event_type = event.get("type")
                    if event_type not in _PUBLIC_EVENTS:
                        logger.warning("Skipping unsupported agent event: %s", event_type)
                        continue
                    payload = _sanitize_event(event_type, event)
                    yield _sse(event_type, payload)
        except Exception:
            # stream_agent 已将 Agent 运行异常转换为 agent_error；这里只兜底事件流本身的异常。
            logger.exception("SSE stream failed: session_id=%s", body.session_id)
            yield _sse(
                "agent_error",
                {"code": "STREAM_ERROR", "message": "事件流处理失败"},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: str, data: Mapping[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(dict(data), ensure_ascii=False)}\n\n"


def _error_body(code: str, message: str) -> dict[str, Any]:
    return {"success": False, "error_code": code, "message": message}


def _sanitize_event(event: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """只转发公开事件字段，避免把工具参数和原始结果泄露给前端。"""
    if event == "message_delta":
        return {"content": str(data.get("content", ""))}
    if event == "agent_completed":
        return {"final_response": str(data.get("final_response", ""))}
    if event == "agent_error":
        # 上游异常可能包含凭据、请求内容或数据库连接串；详细信息只写服务端日志。
        return {"code": "AGENT_ERROR", "message": "Agent 执行失败，请稍后重试"}
    if event == "tool_started":
        return {
            key: data[key]
            for key in ("tool", "call_id")
            if key in data
        }
    if event == "tool_completed":
        return {
            key: data[key]
            for key in ("tool", "call_id", "ok")
            if key in data
        }
    return {}
