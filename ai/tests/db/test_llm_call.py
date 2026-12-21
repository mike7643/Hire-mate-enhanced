import asyncio
from datetime import UTC, datetime, timedelta

from root_context import sessions_of
from sqlalchemy import delete, event, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker, create_async_engine

from hiremate_ai.db.llm_call import LlmCallLog, delete_llm_calls_before

CUTOFF = datetime(2026, 11, 21, tzinfo=UTC)


def call(created_at: datetime) -> LlmCallLog:
    return LlmCallLog(
        agent="application",
        model="test-model",
        status="OK",
        system_prompt="지시문",
        user_prompt="가상 지원 문서 본문",
        output={"answer": "가상 답"},
        error=None,
        input_tokens=10,
        output_tokens=3,
        latency_ms=120,
        created_at=created_at,
    )


async def saved_times(session: AsyncSession) -> list[datetime]:
    return list(await session.scalars(select(LlmCallLog.created_at).order_by(LlmCallLog.created_at)))


async def test_deletes_only_calls_older_than_the_cutoff(db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            call(CUTOFF - timedelta(days=1)),
            call(CUTOFF - timedelta(seconds=1)),
            call(CUTOFF),
            call(CUTOFF + timedelta(days=1)),
        ]
    )
    await db_session.commit()

    deleted = await delete_llm_calls_before(sessions_of(db_session), CUTOFF)

    assert deleted == 2
    assert await saved_times(db_session) == [CUTOFF, CUTOFF + timedelta(days=1)]


async def test_deletes_every_old_call_a_batch_at_a_time(db_session: AsyncSession) -> None:
    db_session.add_all([call(CUTOFF - timedelta(days=days)) for days in range(1, 6)])
    db_session.add(call(CUTOFF + timedelta(days=1)))
    await db_session.commit()
    connection = db_session.bind
    assert isinstance(connection, AsyncConnection)
    batches: list[int] = []

    def count_deleted(conn: Connection, cursor: object, statement: str, *_: object) -> None:
        if "DELETE" in statement:
            batches.append(getattr(cursor, "rowcount", -1))

    event.listen(connection.sync_connection, "after_cursor_execute", count_deleted)
    try:
        deleted = await delete_llm_calls_before(sessions_of(db_session), CUTOFF, batch_size=2)
    finally:
        event.remove(connection.sync_connection, "after_cursor_execute", count_deleted)

    assert deleted == 5
    assert await saved_times(db_session) == [CUTOFF + timedelta(days=1)]
    # 한 번의 DELETE가 batch_size줄을 넘기지 않는다
    assert sum(batches) == 5
    assert max(batches) == 2


async def test_returns_zero_when_no_call_is_old_enough(db_session: AsyncSession) -> None:
    sessions = sessions_of(db_session)
    assert await delete_llm_calls_before(sessions, CUTOFF) == 0

    db_session.add(call(CUTOFF + timedelta(hours=1)))
    await db_session.commit()

    assert await delete_llm_calls_before(sessions, CUTOFF) == 0
    assert await saved_times(db_session) == [CUTOFF + timedelta(hours=1)]


async def test_does_not_wait_for_calls_another_worker_is_deleting(database_url: str) -> None:
    """다른 워커가 지우려고 잡은 줄은 기다리지 않고 건너뛴다. 그 줄은 잡은 워커나 다음 주기가 지운다."""
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session:
            session.add_all([call(CUTOFF - timedelta(days=days)) for days in (1, 2, 3)])
            await session.commit()
        async with sessions() as other_worker:
            oldest = select(LlmCallLog.id).order_by(LlmCallLog.created_at).limit(1).with_for_update()
            assert await other_worker.scalar(oldest) is not None

            deleted = await asyncio.wait_for(delete_llm_calls_before(sessions, CUTOFF), timeout=5)

            assert deleted == 2
            await other_worker.rollback()
        assert await delete_llm_calls_before(sessions, CUTOFF) == 1
    finally:
        async with sessions() as session:
            await session.execute(delete(LlmCallLog))
            await session.commit()
        await engine.dispose()
