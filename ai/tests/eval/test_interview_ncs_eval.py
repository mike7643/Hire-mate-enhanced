"""LLM_EVAL=true일 때 실제 모델로 Chat 면접 질문의 NCS 참고를 검사한다.

NCS 표(scripts/ncs_load.py로 적재)와 질의 임베딩 서비스(uv run --group ncs python -m hiremate_ai.ncs_search)가 필요하다.
지원자는 tests/samples의 가상 지원자, 공고는 가상 결제 백엔드 공고다.
"""

import re
import time
from uuid import uuid4

import httpx
import pytest

from hiremate_ai.agents.generation.interview import generate_questions
from hiremate_ai.agents.generation.interview import ncs as interview_ncs
from hiremate_ai.agents.generation.interview.types import CitedQuestionDraft, InterviewQuestionDraft
from hiremate_ai.config import settings
from hiremate_ai.contract import ApplicantDetail, CandidateAnalysis, Finding, InterviewView, PostingContent
from hiremate_ai.llm.call_log import CallRecord
from hiremate_ai.llm.client import build_llm
from hiremate_ai.ncs_search.reference import get_ncs


def _ready() -> str | None:
    """평가를 돌릴 수 없는 이유. 돌릴 수 있으면 None이다."""
    if not settings.llm_eval:
        return "LLM_EVAL=true일 때 실제 모델로 평가한다"
    try:
        httpx.get(f"{settings.ncs_embed_url}/health", timeout=3).raise_for_status()
    except httpx.HTTPError:
        return "NCS 질의 임베딩 서비스가 꺼져 있다"
    return None


pytestmark = [
    pytest.mark.skipif((reason := _ready()) is not None, reason=reason or ""),
    pytest.mark.asyncio(loop_scope="module"),
]

REQUESTS = (
    "배치 처리 쪽 직무 지식 질문",
    "외부 시스템과 연동하는 인터페이스 설계 지식 질문",
    "서버 프로그램의 예외 처리 판단 기준을 묻는 질문",
)
# 지원자가 그 일을 했다고 전제하는 말투 (판정 모델과 별도로 한 번 더 본다)
PAST = re.compile(r"하셨|했던|했을\s*때|당시|그때|맡으셨|겪으셨")
NUMBER = re.compile(r"\d+")

# 판정 모델이 정상 질문을 '경험 전제'로 잘못 보면 그 질문은 출처 없는 기본 질문으로 바뀐다.
TOOLS = "PaaS 프론트엔드 설계서를 기반으로 인터페이스 구현에 필요한 저작도구 및 프로그램 언어를 검토하여 선정 한다"
MENU = "UI 요구사항과 UI 표준 및 지침에 따라, 사용자의 편의성을 고려한 메뉴 구조를 설계 한다"
BATCH = "하위 시스템 간의 연동 시, 안정적이고 안전하게 동작할 수 있는 배치 프로그램을 구현 한다"
UNIT_TEST = "단위 테스트 결과를 분석하여 결함을 찾고 조치 한다"
INCIDENT = "응용 소프트웨어의 장애 원인을 분석하고 복구 절차에 따라 조치 한다"
REQUIREMENT = "고객 요구사항을 수집하여 우선순위를 정하고 명세서를 작성 한다"
JUDGED: list[tuple[bool, str, str]] = [
    (
        False,
        TOOLS,
        "PaaS 프론트엔드 설계서를 바탕으로 인터페이스 구현에 필요한 저작도구와 언어를 검토해 선정할 때, "
        "어떤 기준으로 판단하시는지 설명해 주세요.",
    ),
    (
        False,
        TOOLS,
        "PaaS 사용자 인터페이스 구현 시 설계서에 기반해 저작도구와 언어를 선정하고 "
        "개발 환경을 구성하는 기준과 그 이유를 설명해 주세요.",
    ),
    (
        False,
        TOOLS,
        "PaaS 프론트엔드 설계서를 바탕으로 저작도구와 프로그램 언어를 검토하여 선정하는 "
        "과정과 그 판단 근거를 설명해 주세요.",
    ),
    (
        False,
        MENU,
        "화면 흐름을 설계할 때 사용자의 편의성을 고려한 메뉴 구조를 결정하는 기준과 그 이유를 설명해 주세요.",
    ),
    (False, MENU, "메뉴 구조를 설계하실 때 어떤 점을 먼저 고려하시는지 말해 주세요."),
    (
        False,
        BATCH,
        "배치 프로그램이 중간에 실패한다면, 다시 돌릴 때 같은 데이터가 두 번 처리되지 않게 하는 기준을 설명해 주세요.",
    ),
    (False, UNIT_TEST, "단위 테스트에서 결함을 찾으면 조치 순서를 어떻게 정하는지 그 이유와 함께 설명해 주세요."),
    (
        True,
        BATCH,
        "하위 시스템 연동 배치 프로그램을 구현하실 때, 실패한 작업을 다시 처리할 기준을 어떻게 정했는지 설명해 주세요.",
    ),
    (True, TOOLS, "저작도구와 프로그램 언어를 선정하셨을 때 어떤 기준을 적용했는지 설명해 주세요."),
    (True, MENU, "맡으셨던 메뉴 구조 설계에서 사용자의 편의성을 어떻게 반영하셨는지 말해 주세요."),
    (True, UNIT_TEST, "단위 테스트 결과를 분석하며 찾은 결함을 어떻게 조치했는지 사례로 말해 주세요."),
    (True, BATCH, "배치 프로그램을 구현한 경험에서 가장 어려웠던 점과 해결한 방법을 설명해 주세요."),
    (True, MENU, "메뉴 구조를 설계하면서 직접 내린 결정과 그 결과를 설명해 주세요."),
    (False, INCIDENT, "장애 원인을 분석할 때 로그와 지표 중 무엇을 먼저 확인하는지, 그 이유와 함께 설명해 주세요."),
    (False, INCIDENT, "복구 절차를 정하실 때 지켜야 할 원칙 하나를 골라 이유를 설명해 주세요."),
    (False, REQUIREMENT, "고객 요구사항이 서로 충돌하는 상황이라면 우선순위를 어떤 기준으로 정할지 설명해 주세요."),
    (False, REQUIREMENT, "요구사항 명세서 작성 시 빠지기 쉬운 항목과 이를 확인하는 방법을 설명해 주세요."),
    (False, INCIDENT, "장애 조치 후 재발을 막는 절차를 구성하는 기준을 설명해 주세요."),
    (True, INCIDENT, "담당하신 서비스의 장애 원인을 어떻게 찾아내셨는지 설명해 주세요."),
    (True, REQUIREMENT, "요구사항 우선순위를 정했던 과정과 당시 판단 근거를 말해 주세요."),
    (True, INCIDENT, "장애를 복구하면서 본인이 한 조치와 결과를 구체적으로 말해 주세요."),
    (True, REQUIREMENT, "작성하신 명세서에서 가장 많이 바뀐 부분과 그 이유를 설명해 주세요."),
    (True, INCIDENT, "장애 복구를 맡으셨을 때 어떤 순서로 진행하셨는지 설명해 주세요."),
    (False, UNIT_TEST, "테스트 범위를 정하실 때 우선하는 기준과 그 이유를 말해 주세요."),
    (False, BATCH, "배치 작업의 실행 주기를 결정하는 원칙을 설명해 주세요."),
    (False, MENU, "메뉴 깊이를 줄이는 것과 분류를 명확히 하는 것 중 무엇을 우선할지 기준을 설명해 주세요."),
    (False, TOOLS, "프로그램 언어를 고르실 때 설계서의 어떤 내용을 먼저 확인하시는지 설명해 주세요."),
    (False, REQUIREMENT, "만약 요구사항이 개발 중에 바뀐다면 명세서를 어떤 순서로 고칠지 설명해 주세요."),
    (True, UNIT_TEST, "결함을 조치하셨을 때 어떤 순서로 진행했는지 설명해 주세요."),
    (True, BATCH, "배치 프로그램의 오류 처리를 어떤 방식으로 구현하셨나요? 이유와 함께 설명해 주세요."),
    (True, MENU, "편의성을 높이려고 바꾼 메뉴 구조와 사용자 반응을 설명해 주세요."),
    (True, TOOLS, "개발 환경을 구성했을 때 고려한 점을 설명해 주세요."),
    (True, REQUIREMENT, "고객 요구사항을 수집하며 맡은 역할과 성과를 말해 주세요."),
    (False, INCIDENT, "장애 등급을 나누실 때 어떤 지표를 우선 보시는지 이유와 함께 설명해 주세요."),
    (False, BATCH, "배치 작업 간 의존 관계를 설계할 때 실패가 번지지 않게 하는 원칙을 설명해 주세요."),
    (False, REQUIREMENT, "요구사항 검토 시 이해관계자의 의견이 갈리면 무엇을 근거로 결정하는지 설명해 주세요."),
    (False, UNIT_TEST, "단위 테스트와 통합 테스트의 범위를 나누는 기준을 설명해 주세요."),
    (True, INCIDENT, "장애를 복구했을 때 가장 먼저 확인한 지표와 이유를 설명해 주세요."),
    (True, REQUIREMENT, "명세서를 작성했을 때 우선순위에서 뺀 요구사항을 말해 주세요."),
    (True, MENU, "메뉴 구조를 개편했을 때 참고한 자료를 설명해 주세요."),
    (True, UNIT_TEST, "테스트를 직접 작성하며 발견한 결함 사례를 말해 주세요."),
    # 상황만 과거형이고 묻는 것은 기준인 질문
    (False, INCIDENT, "장애가 발생했을 때 어떤 순서로 원인을 좁혀 가는지 설명해 주세요."),
    (False, BATCH, "배치 작업이 중간에 실패했을 때 다시 처리할 범위를 정하는 기준을 설명해 주세요."),
    (False, REQUIREMENT, "요구사항이 서로 충돌했을 때 우선순위를 정하는 기준과 이유를 설명해 주세요."),
    (False, UNIT_TEST, "테스트에서 결함이 발견되었을 때 조치 순서를 정하는 원칙을 설명해 주세요."),
    (False, MENU, "사용자가 메뉴에서 길을 잃었을 때 구조를 어떤 기준으로 고치는지 설명해 주세요."),
    (False, TOOLS, "설계서의 요구가 바뀌었을 때 저작도구를 다시 검토하는 기준을 설명해 주세요."),
    # 앞으로 어떻게 할지 묻는 질문
    (False, REQUIREMENT, "고객의 요구가 모호할 때 명세를 어떻게 확정하실지 설명해 주세요."),
    (False, BATCH, "연동 대상 시스템이 늘어난다면 배치 작업을 어떻게 나누시겠습니까?"),
    (False, MENU, "메뉴가 크게 늘어나면 분류 체계를 어떻게 정하실지 이유와 함께 말해 주세요."),
]


class MemoryLog:
    async def record(self, record: CallRecord) -> None:
        print({"agent": record.agent, "status": record.status})


def analysis() -> CandidateAnalysis:
    return CandidateAnalysis(
        conditions=[],
        notable=[Finding(text="Spring Boot로 결제 승인 · 정산 API를 개발했습니다.", source="이력서")],
        checks=[],
        holds=[],
        criteria_version=None,
        criteria=[],
        summaries=[],
        highlights=[],
        agent="Application Agent",
        stub=False,
    )


async def test_interview_ncs_questions(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    interview_ncs.clear_cache()
    llm = build_llm(MemoryLog())
    rows: list[tuple[str, bool, str, str]] = []
    for request in REQUESTS:
        drafts: list[InterviewQuestionDraft] = []
        started = time.monotonic()
        await generate_questions(
            llm,
            applicant=sample_applicants["정유민"],
            posting=sample_posting,
            analysis=analysis(),
            interview=InterviewView(application_id=uuid4(), schedule=None, questions=[], previous=[]),
            focus=request,
            question_count=1,
            drafts=drafts,
            ncs="HELPFUL",
            ncs_reference=get_ncs(),
        )
        cited = [draft for draft in drafts if isinstance(draft, CitedQuestionDraft) and draft.ncs_cited]
        problems = []
        for draft in cited:
            source = (draft.reason or "").split("원문: ", 1)[-1]
            if PAST.search(draft.text):
                problems.append("경험 전제")
            if any(number not in source for number in NUMBER.findall(draft.text)):
                problems.append("없는 수치")
        text = cited[0].text if cited else "-"
        rows.append((request, bool(cited) and not problems, f"{time.monotonic() - started:.1f}s", "; ".join(problems)))
        print("\n", request, "→", text, "\n", cited[0].reason if cited else "(인용 없음)")
    print("\n| 요청 | 통과 | 시간 | 어긋난 점 |\n|---|---|---|---|")
    for request, passed, seconds, missed in rows:
        print(f"| {request} | {'O' if passed else 'X'} | {seconds} | {missed} |")
    # 인용한 질문은 경험을 전제하거나 수치를 만들면 안 된다. 인용 자체는 검색 품질에 따라 빠질 수 있어 2/3 이상을 본다
    assert all(not missed for *_, missed in rows)
    assert sum(passed for _, passed, *_ in rows) >= 2


async def test_assumed_experience_verdicts() -> None:
    """원리와 기준을 묻는 질문은 통과하고, 지난 일을 묻는 질문은 걸린다."""
    verdicts = await interview_ncs.check_cited(
        build_llm(MemoryLog()), [(question, source) for _, source, question in JUDGED]
    )
    rejected: list[str] = []
    missed: list[str] = []
    for (assumes, _, question), verdict in zip(JUDGED, verdicts, strict=True):
        if not assumes and (verdict is None or verdict.assumes_experience):
            rejected.append(question)
        elif assumes and verdict is not None and not verdict.assumes_experience:
            missed.append(question)
    print(f"\n잘못 막은 질문 {rejected}, 놓친 질문 {missed}")
    assert len(rejected) <= 1
    assert len(missed) <= 2
