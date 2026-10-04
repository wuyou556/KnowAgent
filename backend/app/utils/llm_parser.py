from typing import Dict
from langchain_openai import ChatOpenAI
from langchain.messages import SystemMessage, HumanMessage
from app.config import get_settings
from app.schemas.knowledge_parse import LLM_ParsedKnowledge, ParsedKnowledge

SYSTEM_PROMPT = """
你是一个知识点拆分专家。请将下面的 Markdown 文档拆分为三层结构的知识点：

层级规则：
- Level 1 (大知识点): 主题性的大分类，如"Python 基础语法"、"数据结构"
- Level 2 (子知识点): 具体的知识主题，如"列表操作"、"字典用法"
- Level 3 (讲解内容): 每个子知识点下的详细讲解，保留原文

命名约束：
- L2 和 L3 的标题**不能相同**
- 如果某个 L2 下只有 1 条内容，L3 标题必须比 L2 更具体
  例如 L2="call" → L3="call 的语法与示例"，而不是 L3="call"
- L3 标题用「作用」「语法」「示例」「注意事项」等标准词

合并规则：
- 相关的小主题（如 call/apply/bind）应合并到同一个 L2
- 防抖、节流、this 指向等属于"函数进阶"，不要单独提为 L1

返回格式（严格 JSON）：
{
  "major_points": [
    {
      "title": "大知识点名称",
      "children": [
        {
          "title": "子知识点名称",
          "children": [
            {
              "title": "内容点标题",
              "content": "详细讲解内容"
            }
          ]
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

    def _generate_full_titles(self, raw_data: LLM_ParsedKnowledge) -> Dict:
        """为所有知识点生成 full_title，返回完整的树形结构"""
        major_points = []

        for major in raw_data.major_points:
            major_title = major.title
            major_full = major_title

            sub_points = []
            for sub in major.children:
                sub_title = sub.title
                sub_full = f"{major_full}/{sub_title}"

                content_points = []
                for content in sub.children:
                    content_title = content.title
                    content_full = f"{sub_full}/{content_title}"
                    content_points.append({
                        "title": content_title,
                        "full_title": content_full,
                        "level": 3,
                        "content": content.content
                    })

                sub_points.append({
                    "title": sub_title,
                    "full_title": sub_full,
                    "level": 2,
                    "children": content_points
                })

            major_points.append({
                "title": major_title,
                "full_title": major_full,
                "level": 1,
                "children": sub_points
            })

        return {"major_points": major_points}

    async def parse_markdown(self, markdown_content: str) -> ParsedKnowledge:
        """
        将 Markdown 文本拆分为三层知识点结构

        Args:
            markdown_content: 原始 Markdown 文本

        Returns:
            ParsedKnowledge: 结构化的知识点树
        """
        # 1. 调用 LLM 拆分
        result = await self._call_llm(markdown_content)

        # 2. 生成 full_title
        structured_result = self._generate_full_titles(result)

        # 3. 验证并返回
        return ParsedKnowledge(**structured_result)

        