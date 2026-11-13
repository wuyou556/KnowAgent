"""Agent 测试共用的假模型。"""

import json
import re

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGenerationChunk


class RecordingFakeChatModel(GenericFakeChatModel):
    """记录每次调用收到的消息；补上 bind_tools（原版直接抛 NotImplementedError）。"""

    calls: list = []
    bound_tools: list = []

    def bind_tools(self, tools, **kwargs):
        self.bound_tools = list(tools)
        return self

    async def ainvoke(self, input, config=None, **kwargs):
        # 模拟真实接口的协议约束，避免假模型接受缺失或重复的工具结果。
        pending = set()
        for message in input:
            if isinstance(message, ToolMessage):
                assert message.tool_call_id in pending, "工具结果缺少对应调用或重复返回"
                pending.remove(message.tool_call_id)
            else:
                assert not pending, f"工具调用缺少 ToolMessage: {pending}"
                if isinstance(message, AIMessage):
                    pending = {tc["id"] for tc in message.tool_calls}
        assert not pending, f"工具调用缺少 ToolMessage: {pending}"
        self.calls.append(list(input))
        return await super().ainvoke(input, config, **kwargs)

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        # 原版流式只切 content，会丢掉 tool_calls；
        # 这里像真实 ChatOpenAI 一样，把 tool_calls 作为 tool_call_chunks 推出
        message = self._generate(messages, stop=stop, run_manager=run_manager).generations[0].message
        for token in re.split(r"(\s)", message.text):
            if not token:
                continue
            chunk = ChatGenerationChunk(message=AIMessageChunk(content=token, id=message.id))
            if run_manager:
                run_manager.on_llm_new_token(token, chunk=chunk)
            yield chunk
        if message.tool_calls:
            yield ChatGenerationChunk(message=AIMessageChunk(
                content="",
                id=message.id,
                tool_call_chunks=[
                    {"name": tc["name"], "args": json.dumps(tc["args"]), "id": tc["id"], "index": i}
                    for i, tc in enumerate(message.tool_calls)
                ],
            ))


class FailingFakeChatModel(RecordingFakeChatModel):
    async def ainvoke(self, input, config=None, **kwargs):
        raise RuntimeError("upstream 503")


def make_llm(responses: list[AIMessage]) -> RecordingFakeChatModel:
    return RecordingFakeChatModel(messages=iter(responses), calls=[], bound_tools=[])
