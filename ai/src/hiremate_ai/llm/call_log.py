import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiremate_ai.db.llm_call import LlmCallLog

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallRecord:
    """LLM 호출 한 번의 결과."""

    agent: str
    model: str
    status: Literal["OK", "ERROR"]
    system: str
    user: str
    output: dict[str, Any] | None
    error: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


class CallLog(Protocol):
    async def record(self, record: CallRecord) -> None: ...


_bodiless: ContextVar[bool] = ContextVar("bodiless_call_log", default=False)


@contextmanager
def without_bodies() -> Iterator[None]:
    """이 안의 모델 호출은 지시문, 입력, 출력 없이 기록한다. 지원자가 지원서를 쓰는 동안의 호출에 쓴다.

    제출 전 지원 문서와 대화는 지원자가 제출하지 않으면 남기지 않는다. 오류는 원인 종류만 남긴다.
    """
    token = _bodiless.set(True)
    try:
        yield
    finally:
        _bodiless.reset(token)


def bodiless(record: CallRecord) -> CallRecord:
    """본문을 비운 기록. without_bodies 안이 아니면 그대로다."""
    if not _bodiless.get():
        return record
    error = None if record.error is None else record.error.split(":", 1)[0][:200]
    return replace(record, system="", user="", output=None, error=error)


class DbCallLog:
    """호출 기록을 ai.llm_calls에 저장한다. 저장에 실패해도 Agent 호출은 실패시키지 않는다."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(self, record: CallRecord) -> None:
        record = bodiless(record)
        try:
            async with self._sessions() as session:
                session.add(
                    LlmCallLog(
                        agent=record.agent,
                        model=record.model,
                        status=record.status,
                        system_prompt=record.system,
                        user_prompt=record.user,
                        output=record.output,
                        error=record.error,
                        input_tokens=record.input_tokens,
                        output_tokens=record.output_tokens,
                        latency_ms=record.latency_ms,
                    )
                )
                await session.commit()
        except Exception:
            log.warning("LLM 호출 로그를 저장하지 못했다 (%s)", record.agent, exc_info=True)
