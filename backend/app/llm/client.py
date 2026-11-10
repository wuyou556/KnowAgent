from langchain_openai import ChatOpenAI

from app.config import get_settings

settings = get_settings()

def create_chat_model() -> ChatOpenAI:
    """主 Agent 使用的对话模型。"""
    return ChatOpenAI(
        model=settings.AGENT_MODEL,
        base_url=settings.DEEPSEEK_BASE_URL,
        api_key=settings.DEEPSEEK_API_KEY,
        temperature=settings.AGENT_TEMPERATURE,
        streaming=True,
    )