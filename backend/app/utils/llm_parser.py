from langchain_openai import ChatOpenAI
from langchain.messages import SystemMessage, HumanMessage
from app.config import get_settings
from app.schemas.knowledge_parse import LLM_ParsedKnowledge, ParsedKnowledge

SYSTEM_PROMPT = """
你是一个知识点整理专家。请将下面的 Markdown 文档整理为两层结构：Category 和 KnowledgePoint。

要求：
- Category 是用于归类的大主题，例如 Python、数据库、计算机网络。
- KnowledgePoint 是相对完整、可独立学习的知识主题。
- 每个 KnowledgePoint 必须生成一份完整、连贯、标准 Markdown 内容。
- Markdown 内容应保留原文的重要知识，不要输出摘要或零散片段。
- 不要输出 level、full_title、object_key、content_titles 或 id，这些字段由后端生成。
- 返回严格 JSON，不要包含 Markdown 代码围栏。

返回格式：
{
  "categories": [
    {
      "title": "Python",
      "knowledge_points": [
        {
          "title": "异步编程",
          "content": "# 异步编程\\n\\n完整的 Markdown 内容"
        }
      ]
    }
  ]
}
"""

class KnowledgeParser:
    def __init__(self):
        settings = get_settings()
        self.llm = ChatOpenAI(
            model="deepseek-flash",
            base_url=settings.DEEPSEEK_BASE_URL,
            api_key=settings.DEEPSEEK_API_KEY,
            temperature=0,
        )
        self.structured_llm = self.llm.with_structured_output(LLM_ParsedKnowledge,method="json_mode")

    async def _call_llm(self, markdown_content: str) -> LLM_ParsedKnowledge:
        messages = [
            SystemMessage(SYSTEM_PROMPT),
            HumanMessage(markdown_content),
        ]
        return await self.structured_llm.ainvoke(messages)

    async def parse_markdown(self, markdown_content: str) -> ParsedKnowledge:
        """
        将 Markdown 文本拆分为三层知识点结构

        Args:
            markdown_content: 原始 Markdown 文本

        Returns:
            ParsedKnowledge: 结构化的知识点树
        """
        return await self._call_llm(markdown_content)


