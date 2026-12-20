"""Agent가 NCS를 참고할 때 쓰는 검색 단계. 요청을 NCS식 업무 문장과 능력단위로 바꾸고, 찾은 문장에 번호를 붙인다.

전체 직무 자료는 능력단위가 많아 후보를 먼저 추린다. 요청의 일상 표현('밤마다 도는 일')으로는 맞는 단위를 놓치므로
업무 문장으로 바꿔(NcsTasks) 요청과 함께 후보를 찾고, 그 후보에서 검색어와 능력단위를 고른다(NcsQuery).
모델은 이름이 비슷한 다른 산업의 단위를 고르기도 해, 직무가 속한 분야의 단위 하나를 코드가 끝에 보탠다(_job_unit).

검색어 만들기의 지시문(system)과 Agent 이름은 부르는 쪽이 정한다. 찾지 못했을 때 HR에게 알릴지, 무슨 말로 알릴지도
부르는 쪽이 정하므로 여기서는 이유(NcsMiss)만 돌려준다.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from hiremate_ai.config import settings
from hiremate_ai.llm.chat import (
    LlmFailureReason,
    LlmOutputError,
    record_interrupted_model_tool,
    reserve_more_model_calls,
)
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block
from hiremate_ai.ncs_search.reference import NcsReference, NcsUnavailable
from hiremate_ai.ncs_search.types import NcsTask, NcsUnit

logger = logging.getLogger(__name__)

MAX_UNITS = 5

TASKS_SYSTEM = (
    """너는 채용 담당자의 요청을 국가직무능력표준(NCS) 직무기술서의 말로 바꾸는 도구다.

규칙:
- 요청이 가리키는 실제 수행 업무만 쓴다. 공고, 면접 질문, 지원자 같은 말은 쓰지 않는다.
- 일상에서 쓰는 말을 그 직무의 전문 용어로 바꾼다.
  예: '옷을 보기 좋게 걸어 둔다' → '매장 상품을 진열하고 디스플레이를 관리한다'
- 그 업무를 부르는 전문 용어가 있으면 문장에 꼭 넣는다. 업무의 대상이 무엇인지도 남긴다.
- 직무와 다른 산업의 업무로 바꾸지 않는다. 요청에 없는 업무, 제품, 수치를 덧붙이지 않는다.
- '… 한다'로 끝나는 짧은 문장을 1개에서 3개 쓴다. 같은 업무를 다른 전문 용어로 부르면 문장을 나눈다.
"""
    + UNTRUSTED_RULE
)

NcsMiss = Literal["NOT_FOUND", "UNAVAILABLE"]
"""찾지 못한 이유. UNAVAILABLE은 DB, 임베딩 서비스, 검색어 만들기의 실패나 시간 초과다."""


class NcsQuery(BaseModel):
    """검색어 만들기 답."""

    tasks: list[str] = Field(max_length=3, description="요청과 관련된 직무 업무나 기준을 설명하는 검색 문장 1~3개")
    units: list[str] = Field(
        description="능력단위 목록에 있는 코드만, 관련도 순으로 최대 5개. 맞는 단위가 없으면 빈 목록"
    )


class NcsTasks(BaseModel):
    """요청을 업무 문장으로 바꾼 답. 후보 능력단위를 찾는 데만 쓴다."""

    tasks: list[str] = Field(max_length=3, description="요청이 가리키는 업무를 직무기술서 말로 쓴 문장 1~3개")


@dataclass(frozen=True)
class NcsSources:
    """이번 요청에서 찾은 NCS 문장. 번호(검색 순서 · 문장 순서) → (묶음, 문장)."""

    items: dict[str, tuple[NcsTask, str]]


async def find_sources(
    llm: LlmClient,
    ncs: NcsReference,
    request: str,
    job: str,
    *,
    agent: str,
    system: str,
    prefix: str = "S",
    request_label: str = "요청",
    strict_units: bool = False,
) -> tuple[NcsSources | None, NcsMiss | None]:
    """요청에 맞는 NCS 문장과, 찾지 못한 이유.

    표가 비어 있으면 모델을 부르지 않는다. DB, 검색어 만들기, 임베딩이 실패하거나 settings.ncs_reference_timeout_seconds
    안에 끝나지 않아도 예외를 내지 않는다.
    """
    try:
        async with asyncio.timeout(settings.ncs_reference_timeout_seconds):
            return await _find(llm, ncs, request, job, agent, system, prefix, request_label, strict_units)
    except TimeoutError:
        logger.warning("NCS 참고가 %s초 안에 끝나지 않았습니다.", settings.ncs_reference_timeout_seconds)
        return None, "UNAVAILABLE"


async def _find(
    llm: LlmClient,
    ncs: NcsReference,
    request: str,
    job: str,
    agent: str,
    system: str,
    prefix: str,
    request_label: str,
    strict_units: bool,
) -> tuple[NcsSources | None, NcsMiss | None]:
    try:
        full_table = await ncs.has_full_table()
        if full_table:
            units = await ncs.units_for(request, await _rewrite(llm, request, job, agent, request_label), job)
        else:
            units = await ncs.units()
    except NcsUnavailable as error:
        logger.warning("NCS 능력단위 목록 조회 실패: %s", error)
        return None, "UNAVAILABLE"
    if not units:
        return None, "NOT_FOUND"
    user = "\n\n".join(
        [data_block("ncs_units", _unit_list(units)), f"직무: {job or '(비어 있음)'}\n{request_label}: {request}"]
    )
    try:
        query, job_unit = await asyncio.gather(
            llm.structured(NcsQuery, agent=agent, system=system, user=user),
            _job_unit(ncs, job if full_table else "", units),
        )
    except LlmOutputError as error:
        if error.reason is LlmFailureReason.BUDGET:
            record_interrupted_model_tool("search_ncs")
        logger.warning("NCS 검색어 만들기 실패: %s", error.reason.value)
        return None, "UNAVAILABLE"
    except Exception as error:
        logger.warning("NCS 검색어 만들기 실패: %s", type(error).__name__)
        return None, "UNAVAILABLE"
    chosen = _known_codes(query.units, units)[:MAX_UNITS]
    if chosen and job_unit is not None and job_unit not in chosen:
        chosen = [*chosen[: MAX_UNITS - 1], job_unit]
    if strict_units and not chosen:
        return None, "NOT_FOUND"
    try:
        found = await ncs.search(request, query.tasks, chosen)
    except NcsUnavailable as error:
        logger.warning("NCS 검색 실패: %s", error)
        return None, "UNAVAILABLE"
    if strict_units:
        found = [task for task in found if task.unit_code in chosen]
    items: dict[str, tuple[NcsTask, str]] = {}
    for task in found:
        for sentence in task.sentences:
            items[f"{prefix}{len(items) + 1}"] = (task, sentence)
    return (NcsSources(items=items), None) if items else (None, "NOT_FOUND")


async def _rewrite(llm: LlmClient, request: str, job: str, agent: str, request_label: str) -> list[str]:
    """후보 단위를 찾을 업무 문장. 바꾸지 못하면 비워 두어 요청만으로 찾게 한다.

    검색어 만들기가 쓸 모델 호출 하나는 남긴다.
    """
    try:
        with reserve_more_model_calls(1):
            answer = await llm.structured(
                NcsTasks,
                agent=agent,
                system=TASKS_SYSTEM,
                user=f"직무: {job or '(비어 있음)'}\n{request_label}: {request}",
            )
    except Exception as error:
        logger.warning("NCS 업무 문장 바꾸기 실패: %s", type(error).__name__)
        return []
    return [task.strip() for task in answer.tasks if task.strip()]


def _known_codes(picked: list[str], units: list[NcsUnit]) -> list[str]:
    """모델이 적은 것 가운데 목록에 있는 코드. 줄을 통째로 적거나 판 번호('_23v6')를 빼고 적어도 받는다."""
    known = {unit.code.split("_")[0]: unit.code for unit in units} | {unit.code: unit.code for unit in units}
    words = (line.split(maxsplit=1)[0] for line in picked if line.strip())
    return list(dict.fromkeys(known[word] for word in words if word in known))


async def _job_unit(ncs: NcsReference, job: str, units: list[NcsUnit]) -> str | None:
    """직무에 가장 가까운 분야를 찾아, 그 분야에서 요청에 가장 가까운 단위를 낸다. 실패하면 모델이 고른 것만 쓴다."""
    if not job:
        return None
    try:
        closest = await ncs.unit_for_job(job, [unit.code for unit in units])
    except NcsUnavailable as error:
        logger.warning("NCS 직무 분야 찾기 실패: %s", error)
        return None
    duty = next((unit.duty_name for unit in units if unit.code == closest), None)
    return next((unit.code for unit in units if unit.duty_name == duty), None)


def _unit_list(units: list[NcsUnit]) -> str:
    """분야마다 제목 하나 아래에 단위를 모은다. 후보는 가까운 순서라 같은 분야의 단위가 떨어져 있다."""
    duties: dict[str, list[str]] = {}
    for unit in units:
        duties.setdefault(unit.duty_name, []).append(f"{unit.code} {unit.name}: {', '.join(unit.task_names)}")
    return "\n".join(line for duty, lines in duties.items() for line in (f"## {duty}", *lines))


def source_path(task: NcsTask) -> str:
    detail = task.task_name or task.kind_name
    return f"{task.duty_name} › {task.unit_name} › {detail}"


def sources_block(sources: NcsSources) -> str:
    return data_block(
        "ncs",
        "\n".join(f"[{number}] {source_path(task)}: {sentence}" for number, (task, sentence) in sources.items.items()),
    )
