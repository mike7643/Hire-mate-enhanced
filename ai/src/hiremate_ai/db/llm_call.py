from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, Text, delete, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from hiremate_ai.db.base import Base


class LlmCallLog(Base):
    """LLM 호출 한 번의 기록 (아키텍처 규칙 3의 AI 호출 로그).

    프롬프트에 지원자 자료가 들어 있으므로 ai 스키마 밖으로 내보내지 않는다.
    보관 기간(LLM_CALL_RETENTION_DAYS, 기본 30일)이 지난 줄은 AI 워커가 지운다.
    """

    __tablename__ = "llm_calls"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    agent: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10))
    system_prompt: Mapped[str] = mapped_column(Text)
    user_prompt: Mapped[str] = mapped_column(Text)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    latency_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


async def delete_llm_calls_before(
    sessions: async_sessionmaker[AsyncSession], before: datetime, *, batch_size: int = 1000
) -> int:
    """before보다 먼저 만든 호출 기록을 지우고 지운 줄 수를 돌려준다.

    오래된 줄부터 batch_size줄씩 지우고 묶음마다 커밋해 표를 오래 잠그지 않는다. 다른 워커가 지우려고 잡은 줄은
    기다리지 않고 건너뛰므로 여러 워커가 함께 돌려도 된다. 건너뛴 줄은 잡은 워커나 다음 실행이 지운다.
    """
    old = (
        select(LlmCallLog.id)
        .where(LlmCallLog.created_at < before)
        .order_by(LlmCallLog.created_at)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
        .cte("old")
    )
    batch = delete(LlmCallLog).where(LlmCallLog.id.in_(select(old.c.id))).returning(LlmCallLog.id)
    deleted = 0
    while True:
        async with sessions() as session:
            count = len((await session.scalars(batch)).all())
            await session.commit()
        if not count:
            return deleted
        deleted += count
