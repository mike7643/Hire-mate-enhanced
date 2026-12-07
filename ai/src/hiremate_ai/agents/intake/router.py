"""Intake Agent 연동: 지원서 확인 대화 /agents/intake/turn.

요청 본문은 IntakeAgent.turn의 매개변수 이름(session, posting, slots, answers, input)을 키로 한 JSON이다.
SSE로 처리 단계(status)를 먼저 보내고 마지막 done 이벤트에 IntakeTurnResult를 담는다.
지원자가 제출하기 전 자료라 모델 호출 로그에 본문을 남기지 않는다.
"""

import asyncio
from collections.abc import AsyncIterator
from functools import cache

from fastapi import APIRouter
from fastapi.sse import EventSourceResponse, ServerSentEvent

from hiremate_ai.agents.intake.graph import IntakeSessions
from hiremate_ai.agents.intake.types import IntakeStatus, IntakeTurnRequest, IntakeTurnResult
from hiremate_ai.llm.call_log import without_bodies
from hiremate_ai.llm.client import LlmDep

router = APIRouter(prefix="/agents/intake", tags=["intake"])


@cache
def intake_sessions() -> IntakeSessions:
    """ai 서버 프로세스 하나의 확인 대화 세션들."""
    return IntakeSessions()


@router.post("/turn", response_class=EventSourceResponse)
async def turn(body: IntakeTurnRequest, llm: LlmDep) -> AsyncIterator[ServerSentEvent]:
    steps: asyncio.Queue[str | None] = asyncio.Queue()

    async def run() -> IntakeTurnResult:
        try:
            return await intake_sessions().turn(llm, body, steps.put_nowait)
        finally:
            steps.put_nowait(None)

    with without_bodies():
        task = asyncio.create_task(run())
    try:
        while (step := await steps.get()) is not None:
            yield ServerSentEvent(event="status", raw_data=IntakeStatus(text=step).model_dump_json(by_alias=True))
        # 실패하면 done 없이 끝나고, backend는 AI 오류로 답한다
        result = await task
        yield ServerSentEvent(event="done", raw_data=result.model_dump_json(by_alias=True))
    finally:
        task.cancel()
