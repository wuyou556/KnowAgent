import asyncio
import logging

from app.database import SessionLocal

logger = logging.getLogger(__name__)

async def run_worker(*, process_once, reset_stale=None, session_factory=SessionLocal,
                     idle_seconds=5.0, sleep=asyncio.sleep, max_iterations=None):
    # 1. 启动时跑一次 stale 重置（reset_stale 为 None 就跳过）, 独立开一个 session，用完关掉
    if reset_stale is not None:
        with session_factory() as db:
            reset_rowcount = reset_stale(db, 40)
        logger.info("启动时重置了 %d 条 stale 任务", reset_rowcount)

    # 2. 进入循环(max_iterations=None 时永久运行)
    i = 0
    consecutive_errors = 0
    while max_iterations is None or i < max_iterations:
        i += 1    
        try:
            with session_factory() as db:
                process = await process_once(db)
            consecutive_errors = 0
        except Exception:
            logger.exception("process_once 执行异常")
            consecutive_errors = min(consecutive_errors + 1, 8) 
            backoff = min(idle_seconds * (2 ** (consecutive_errors - 1)), 60.0)
            await sleep(backoff)
            continue
        if not process:
            await sleep(idle_seconds)


    