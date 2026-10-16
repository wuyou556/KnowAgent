"""worker 轮询骨架测试：全部用假依赖，不碰数据库、不真 sleep。

运行：
    .venv/Scripts/python.exe -m pytest tests/test_parse_worker.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

import pytest

from app.worker.base import run_worker


# ---------- 假依赖 ----------

class FakeSession:
    """只记录自己有没有被关掉。

    真实的 SQLAlchemy Session 支持 `with`，退出时自动 close，
    假对象必须模仿同样的接口，否则测的就不是生产代码的真实路径。
    """

    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False  # 不吞异常


class FakeSessionFactory:
    """每次调用造一个新 session，并留下记录，便于断言"每轮一个新 session"。"""

    def __init__(self):
        self.sessions: list[FakeSession] = []

    def __call__(self) -> FakeSession:
        session = FakeSession()
        self.sessions.append(session)
        return session


class FakeSleep:
    """替代 asyncio.sleep：记录每次睡了多久，但不真睡。"""

    def __init__(self):
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


class FakeProcessor:
    """替代 process_once：按预设脚本逐轮返回 bool 或抛异常。"""

    def __init__(self, script: list):
        self.script = list(script)
        self.sessions_seen: list = []

    async def __call__(self, db) -> bool:
        self.sessions_seen.append(db)
        step = self.script.pop(0) if self.script else False
        if isinstance(step, Exception):
            raise step
        return step


# ---------- 用例 ----------

def test_worker_runs_stale_reset_once_at_startup():
    """启动时跑一次 stale 重置，之后每轮不再跑。"""
    reset_calls = []
    run = run_worker(
        process_once=FakeProcessor([True, True, True]),
        # base 会以 reset_stale(db, timeout_minutes) 调用
        reset_stale=lambda db, timeout: reset_calls.append(db) or 0,
        session_factory=FakeSessionFactory(),
        sleep=FakeSleep(),
        max_iterations=3,
    )
    asyncio.run(run)

    assert len(reset_calls) == 1


def test_worker_skips_sleep_when_there_was_work():
    """有活干时不 sleep，连续领任务不应被 idle 间隔拖慢。"""
    sleep = FakeSleep()
    asyncio.run(
        run_worker(
            process_once=FakeProcessor([True, True, True]),
            session_factory=FakeSessionFactory(),
            sleep=sleep,
            max_iterations=3,
        )
    )

    assert sleep.calls == []


def test_worker_sleeps_idle_interval_when_queue_empty():
    """队列空时按 idle_seconds 休息，不能空转打满 CPU。"""
    sleep = FakeSleep()
    asyncio.run(
        run_worker(
            process_once=FakeProcessor([False, False]),
            session_factory=FakeSessionFactory(),
            idle_seconds=7.0,
            sleep=sleep,
            max_iterations=2,
        )
    )

    assert sleep.calls == [7.0, 7.0]


def test_worker_survives_exception_from_process_once():
    """某一轮炸了，循环必须继续 —— worker 挂掉就再也没人解析了。"""
    processor = FakeProcessor([RuntimeError("数据库断了"), True, True])
    sleep = FakeSleep()
    asyncio.run(
        run_worker(
            process_once=processor,
            session_factory=FakeSessionFactory(),
            sleep=sleep,
            max_iterations=3,
        )
    )

    assert len(processor.sessions_seen) == 3


def test_worker_sleeps_after_an_exception():
    """出错后要退避一下再试，否则错误会被疯狂重试。"""
    sleep = FakeSleep()
    asyncio.run(
        run_worker(
            process_once=FakeProcessor([RuntimeError("boom")]),
            session_factory=FakeSessionFactory(),
            idle_seconds=3.0,
            sleep=sleep,
            max_iterations=1,
        )
    )

    assert sleep.calls == [3.0]


def test_worker_uses_a_fresh_session_each_iteration():
    """每轮独立 session：上一轮事务脏了不能污染下一轮。"""
    factory = FakeSessionFactory()
    processor = FakeProcessor([True, True, True])
    asyncio.run(
        run_worker(
            process_once=processor,
            session_factory=factory,
            sleep=FakeSleep(),
            max_iterations=3,
        )
    )

    # 3 轮 + 启动时的 stale 重置没传，所以正好 3 个
    assert len(factory.sessions) == 3
    assert len(set(map(id, processor.sessions_seen))) == 3


def test_worker_closes_every_session():
    """每轮的 session 都要关掉，包括出异常那轮，否则连接池会漏。"""
    factory = FakeSessionFactory()
    asyncio.run(
        run_worker(
            process_once=FakeProcessor([True, RuntimeError("boom"), False]),
            session_factory=factory,
            sleep=FakeSleep(),
            max_iterations=3,
        )
    )

    assert all(s.closed for s in factory.sessions)
