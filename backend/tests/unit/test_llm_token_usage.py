"""验证主 Agent 的流式调用能够接收模型返回的用量。"""

from types import SimpleNamespace

import pytest
from langchain_core.messages import HumanMessage

from app.llm import client


@pytest.mark.asyncio
async def test_agent_stream_requests_and_records_token_usage(monkeypatch):
    monkeypatch.setattr(client.model_settings, "DEEPSEEK_API_KEY", "测试密钥")
    model = client.create_chat_model()
    requests = []

    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def __aiter__(self):
            return self.chunks()

        async def chunks(self):
            yield {"choices": [{"delta": {"role": "assistant", "content": "你好"}, "index": 0}]}
            yield {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}}

    async def create(**kwargs):
        requests.append(kwargs)
        return Response()

    model.async_client = SimpleNamespace(create=create)
    chunks = [chunk async for chunk in model.astream([HumanMessage(content="你好")])]

    assert requests[0]["stream_options"] == {"include_usage": True}
    usage = next(chunk.usage_metadata for chunk in chunks if chunk.usage_metadata)
    assert usage["input_tokens"] == 12
    assert usage["output_tokens"] == 3
    assert usage["total_tokens"] == 15
