"""LLM adapters: classify H2 metadata, or generate a full-text fallback draft."""
import json
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from langchain_openai import ChatOpenAI
from langchain.messages import SystemMessage, HumanMessage
from app.config.models import get_chat_model_settings
from app.schemas.knowledge_parse import ParsedKnowledge


class Assignment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    heading_id: str
    category_id: UUID | None
    new_category: str | None


class Classifications(BaseModel):
    model_config = ConfigDict(extra='forbid')
    assignments: list[Assignment]


CLASSIFY_PROMPT = '''仅对给出的 H2 标题分类。每个 heading_id 恰好出现一次。优先选择已有分类，
返回其 category_id 并令 new_category 为 null；确无合适分类时 category_id 为 null，
new_category 为新分类名称。不得生成正文、改写标题或虚构已有分类 ID。返回 JSON：
{"assignments":[{"heading_id":"h1","category_id":null,"new_category":"分类名"}]}'''

SYSTEM_PROMPT = '''将 Markdown 整理为 Category 和 KnowledgePoint 草稿，保留原文重要知识。
优先复用候选分类，已有分类返回 category_id 和 title，新分类 category_id 为 null。
每个知识点输出 title 和完整 Markdown content。不要输出 id、level、full_title、object_key、content_titles。
返回 JSON：{"categories":[{"category_id":null,"title":"分类名","knowledge_points":[{"title":"标题","content":"正文"}]}]}'''


class KnowledgeParser:
    def __init__(self):
        settings = get_chat_model_settings()
        self.llm = ChatOpenAI(model='deepseek-flash', base_url=settings.DEEPSEEK_BASE_URL,
                              api_key=settings.DEEPSEEK_API_KEY, temperature=0)
        self.structured_llm = self.llm.with_structured_output(ParsedKnowledge, method='json_mode')
        self.classifier = self.llm.with_structured_output(Classifications, method='json_mode')

    async def classify_headings(self, payload: dict) -> Classifications:
        return await self.classifier.ainvoke([SystemMessage(CLASSIFY_PROMPT),
            HumanMessage(json.dumps(payload, ensure_ascii=False))])

    async def _call_llm(self, markdown_content: str, categories=None) -> ParsedKnowledge:
        payload = {'categories': categories or [], 'markdown': markdown_content}
        return await self.structured_llm.ainvoke([SystemMessage(SYSTEM_PROMPT),
            HumanMessage(json.dumps(payload, ensure_ascii=False))])

    async def parse_markdown(self, markdown_content: str, categories=None) -> ParsedKnowledge:
        return await self._call_llm(markdown_content, categories)
