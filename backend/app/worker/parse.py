import asyncio, logging
from app.database import SessionLocal
from app.crud.task import claim_next_source, mark_source_failed, reset_stale_sources
from app.services.llm_parse_service import LLMOutputError, ParseService
from app.worker.base import run_worker
from app.utils.llm_parser import KnowledgeParser
from app.services.knowledge_service import LocalFileStorage
from app.config import get_settings
from app.exceptions import KnowAgentError
from pydantic import ValidationError as PydanticValidationError
from langchain_core.exceptions import OutputParserException


logger = logging.getLogger(__name__)
_parser = KnowledgeParser()
_storage = LocalFileStorage(get_settings().UPLOAD_DIR)


async def process_once(db) -> bool:
    source = claim_next_source(db)
    if not source:
        return False
    logger.info("准备解析 %s", source.name)
    try:
        await ParseService(db, parser=_parser, storage=_storage).parse(source)
    except KnowAgentError as e:
        logger.info("解析失败，不再重试: %s (%s)", source.name, e)
        mark_source_failed(db, source.id, str(e), retryable=False)
    except (FileNotFoundError, UnicodeDecodeError, ValueError,
            PydanticValidationError, OutputParserException, LLMOutputError):
        logger.exception("解析失败，不再重试: %s", source.name)
        mark_source_failed(db, source.id, "文件或解析结果不符合要求", retryable=False)
    except Exception:
        logger.exception("解析出现未预期异常，将重试: %s", source.name)
        mark_source_failed(db, source.id, "解析服务暂时不可用，请稍后重试", retryable=True)
    return True

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    asyncio.run(run_worker(
        process_once=process_once,
        reset_stale=reset_stale_sources,
        idle_seconds=5.0,
        max_iterations=None
    ))


if __name__ == "__main__":
    main()
