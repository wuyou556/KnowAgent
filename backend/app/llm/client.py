from langchain_openai import ChatOpenAI

from app.services.chat_pdf import valid_file_id

from app.config.agent import get_agent_settings
from app.config.models import get_chat_model_settings

agent_settings = get_agent_settings()
model_settings = get_chat_model_settings()

class DeepSeekChatModel(ChatOpenAI):
    def _get_request_payload(self, input_, **kwargs):
        payload = super()._get_request_payload(input_, **kwargs)
        # DeepSeek 对话接口用 max_tokens 限制摘要输出。
        if value := payload.pop("max_completion_tokens", None):
            payload["max_tokens"] = value
        # DeepSeek 的 Chat Completions 要求文件 ID 位于内容块顶层。
        for message in payload.get("messages", []):
            content = message.get("content")
            if message["role"] != "user" or not isinstance(content, list):
                continue
            for index, part in enumerate(content):
                if isinstance(part, dict) and part.get("type") == "file":
                    file = part.get("file")
                    if isinstance(file, dict) and valid_file_id(file.get("file_id")):
                        content[index] = {"type": "file", "file_id": file["file_id"]}
        return payload


def create_chat_model() -> ChatOpenAI:
    """主 Agent 使用的对话模型。"""
    return DeepSeekChatModel(
        model=agent_settings.AGENT_MODEL,
        base_url=model_settings.DEEPSEEK_BASE_URL,
        api_key=model_settings.DEEPSEEK_API_KEY,
        temperature=agent_settings.AGENT_TEMPERATURE,
        streaming=True,
    )

def create_knowledge_organizer_model() -> ChatOpenAI:
    """笔记整理使用独立的短输出调用，为草稿保存预留工具执行时间。"""
    return ChatOpenAI(
        model=agent_settings.AGENT_MODEL,
        base_url=model_settings.DEEPSEEK_BASE_URL,
        api_key=model_settings.DEEPSEEK_API_KEY,
        temperature=0,
        timeout=20,
        max_retries=0,
    )


def create_note_editor_model() -> DeepSeekChatModel:
    """笔记工具调用使用短输出和非思考模式。"""
    return DeepSeekChatModel(
        model=agent_settings.AGENT_MODEL,
        base_url=model_settings.DEEPSEEK_BASE_URL,
        api_key=model_settings.DEEPSEEK_API_KEY,
        temperature=0,
        timeout=20,
        max_retries=0,
        max_tokens=1024,
        extra_body={"thinking": {"type": "disabled"}},
    )
