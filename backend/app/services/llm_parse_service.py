import asyncio

from sqlalchemy.orm import Session

from app.utils.llm_parser import KnowledgeParser
from app.models.knowledge import KnowledgeSource
from app.services.knowledge_service import LocalFileStorage
from app.crud.task import save_parsed_result, mark_source_failed
from app.config import get_settings

class ParseService:
    def __init__(self, db, parser=None, storage=None):
        self.db = db
        self.parser = parser or KnowledgeParser()
        self.storage = storage or LocalFileStorage(get_settings().UPLOAD_DIR)

    async def parse(self, source: KnowledgeSource) -> None:
        raw = await self.storage.read(source.object_key)
        text = raw.decode("utf-8")
        parsed_knowledge = await self.parser.parse_markdown(text)
        if not parsed_knowledge.major_points:
            raise ValueError(f"解析结果为空，未能提取知识点: {source.object_key}")
        save_parsed_result(self.db, source.id, parsed_knowledge.model_dump(mode="json"))



