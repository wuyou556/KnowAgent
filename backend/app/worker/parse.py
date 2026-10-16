import asyncio, logging
from app.database import SessionLocal
from app.crud.task import claim_next_source, mark_source_failed, reset_stale_sources
from app.services.llm_parse_service import ParseService
from app.worker.base import run_worker
from app.utils.llm_parser import KnowledgeParser
from app.services.knowledge_service import LocalFileStorage
from app.config import get_settings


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
    except Exception as e:
        logger.exception("解析失败: %s", source.name)
        mark_source_failed(db, source.id, str(e))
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
