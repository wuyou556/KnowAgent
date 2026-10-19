from pydantic import ValidationError as PydanticValidationError

from app.utils.llm_parser import KnowledgeParser
from app.models.knowledge import KnowledgeSource
from app.services.knowledge_service import LocalFileStorage
from app.crud.task import save_parsed_result
from app.config import get_settings
from app.exceptions import KnowAgentError, LLMError, LLMOutputError, ValidationError

class ParseService:
    def __init__(self, db, parser=None, storage=None):
        self.db = db
        self.parser = parser or KnowledgeParser()
        self.storage = storage or LocalFileStorage(get_settings().UPLOAD_DIR)

    async def parse(self, source: KnowledgeSource) -> None:
        raw = await self.storage.read(source.object_key)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ValidationError(
                f"{source.name} 解码失败，请检查源文件编码是否为 utf-8 格式"
            ) from e
        
        try:
            parsed_knowledge = await self.parser.parse_markdown(text)
        except KnowAgentError:
            raise
        except PydanticValidationError as e:
            # llm输出结果结构错误，在 temperature=0 时重试意义不大
            raise LLMOutputError(f"LLM 返回结构不符合 schema: {source.name}") from e
        except Exception as e:
            # 超时、限流、5xx、网络抖动
            raise LLMError(f"LLM 调用失败: {source.name}") from e
        
        if not parsed_knowledge.major_points:
            raise LLMOutputError(f"解析结果为空，未能提取知识点: {source.name}")
        
        save_parsed_result(self.db, source.id, parsed_knowledge.model_dump(mode="json"))



