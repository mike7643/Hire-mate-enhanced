import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from root_context import sessions_of
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiremate_ai.config import Settings
from hiremate_ai.db.llm_call import LlmCallLog
from hiremate_ai.worker import __main__ as worker_main


async def test_local_worker_leaves_pending_external_batches_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    async def xlen(stream: str) -> int:
        assert stream.endswith(":application-batch")
        return 1

    async def close() -> None:
        pass

    async def run(stop: asyncio.Event) -> None:
        pass

    def forbid_external_client(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("local 워커가 외부 배치 클라이언트를 열었다")

    monkeypatch.setattr(
        worker_main, "settings", Settings(_env_file=None, llm_profile="local", llm_call_retention_days=0)
    )
    monkeypatch.setattr(worker_main, "connect", lambda *_: SimpleNamespace(xlen=xlen, aclose=close))
    monkeypatch.setattr(worker_main, "session_factory", lambda: None)
    monkeypatch.setattr(worker_main, "get_worker_llm", lambda: None)
    monkeypatch.setattr(worker_main, "job_handlers", lambda *_, **__: {})
    monkeypatch.setattr(worker_main, "Worker", lambda *_, **__: SimpleNamespace(run=run))
    monkeypatch.setattr(worker_main.httpx, "AsyncClient", forbid_external_client)
    monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", lambda *_: None)

    await worker_main.main()


def call(created_at: datetime) -> LlmCallLog:
    return LlmCallLog(
        agent="application",
        model="test-model",
        status="OK",
        system_prompt="지시문",
        user_prompt="가상 지원 문서 본문",
        output=None,
        error=None,
        input_tokens=None,
        output_tokens=None,
        latency_ms=120,
        created_at=created_at,
    )


async def stop_purge(purge: asyncio.Task[None]) -> None:
    purge.cancel()
    await asyncio.gather(purge, return_exceptions=True)


async def test_purge_deletes_calls_past_the_retention_period_when_it_starts(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    expired, recent = now - timedelta(days=31), now - timedelta(days=29)
    db_session.add_all([call(expired), call(recent)])
    await db_session.commit()
    first_pass = asyncio.Event()
    delete = worker_main.delete_llm_calls_before

    async def delete_then_tell(*args: Any, **kwargs: Any) -> int:
        try:
            return await delete(*args, **kwargs)
        finally:
            first_pass.set()

    monkeypatch.setattr(worker_main, "delete_llm_calls_before", delete_then_tell)
    purge = asyncio.create_task(worker_main._purge_llm_calls(sessions_of(db_session), retention_days=30))
    try:
        await asyncio.wait_for(first_pass.wait(), timeout=5)
    finally:
        await stop_purge(purge)

    assert list(await db_session.scalars(select(LlmCallLog.created_at))) == [recent]


async def test_purge_tries_again_after_a_failed_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0
    retried = asyncio.Event()

    async def fail_once(*args: Any, **kwargs: Any) -> int:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("DB에 붙지 못했다")
        retried.set()
        return 0

    monkeypatch.setattr(worker_main, "delete_llm_calls_before", fail_once)
    purge = asyncio.create_task(
        worker_main._purge_llm_calls(async_sessionmaker(), retention_days=30, interval_seconds=0)
    )
    try:
        await asyncio.wait_for(retried.wait(), timeout=1)
    finally:
        await stop_purge(purge)


async def test_purge_does_not_run_when_retention_is_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, ...]] = []

    async def record(*args: Any, **kwargs: Any) -> int:
        calls.append(args)
        return 0

    monkeypatch.setattr(worker_main, "delete_llm_calls_before", record)

    await asyncio.wait_for(
        worker_main._purge_llm_calls(async_sessionmaker(), retention_days=0, interval_seconds=0), timeout=1
    )

    assert calls == []


async def test_worker_purges_expired_llm_calls_with_the_configured_retention(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions: async_sessionmaker[AsyncSession] = async_sessionmaker()
    purged = asyncio.Event()
    calls: list[tuple[Any, datetime]] = []

    async def record(used_sessions: Any, before: datetime) -> int:
        calls.append((used_sessions, before))
        purged.set()
        return 0

    async def xlen(stream: str) -> int:
        return 1

    async def close() -> None:
        pass

    async def run(stop: asyncio.Event) -> None:
        await asyncio.wait_for(purged.wait(), timeout=5)

    monkeypatch.setattr(
        worker_main, "settings", Settings(_env_file=None, llm_profile="local", llm_call_retention_days=7)
    )
    monkeypatch.setattr(worker_main, "connect", lambda *_: SimpleNamespace(xlen=xlen, aclose=close))
    monkeypatch.setattr(worker_main, "session_factory", lambda: sessions)
    monkeypatch.setattr(worker_main, "get_worker_llm", lambda: None)
    monkeypatch.setattr(worker_main, "job_handlers", lambda *_, **__: {})
    monkeypatch.setattr(worker_main, "Worker", lambda *_, **__: SimpleNamespace(run=run))
    monkeypatch.setattr(worker_main, "delete_llm_calls_before", record)
    monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", lambda *_: None)
    started = datetime.now(UTC)

    await worker_main.main()

    [(used_sessions, before)] = calls
    assert used_sessions is sessions
    assert started - timedelta(days=7) <= before <= datetime.now(UTC) - timedelta(days=7)
