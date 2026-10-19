import asyncio, logging
from app.database import SessionLocal
from app.crud.task import claim_next_source, mark_source_failed, reset_stale_sources
from app.services.llm_parse_service import ParseService
from app.worker.base import run_worker
from app.utils.llm_parser import KnowledgeParser
from app.services.knowledge_service import LocalFileStorage
from app.config import get_settings
from app.exceptions import KnowAgentError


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
        if e.retryable:
            logger.warning("解析失败，即将重试: %s (%s)", source.name, e)
        else:
            # 预期内的业务失败（文件丢了、编码错），不是 bug，不打全栈
            logger.error("解析失败，不再重试: %s (%s)", source.name, e)
        mark_source_failed(db, source.id, str(e), retryable=e.retryable)
    except Exception as e:
        # 未知异常 = 不知道发生了什么，保守重试；全栈留给这里
        logger.exception("解析出现未预期异常，将重试: %s", source.name)
        mark_source_failed(db, source.id, str(e), retryable=True)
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
