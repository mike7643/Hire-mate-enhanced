"""근거가 나온 곳(회사 경력, 교육이나 개인 프로젝트)으로 충족을 부분 충족으로 바꾸는 규칙."""

from uuid import uuid4

import pytest
from application_context import CRITERIA_VERSION, TODAY, Script, scripted, verdict

from hiremate_ai.agents.analysis.application.extract import ExtractedFact, ExtractedFacts, ExtractedPeriod
from hiremate_ai.agents.analysis.application.graph import ReviewInput, run_review
from hiremate_ai.agents.analysis.application.judge import CriterionVerdict
from hiremate_ai.agents.analysis.application.sources import asks_career
from hiremate_ai.agents.analysis.application.types import Criterion, CriterionResult, EvaluationRules, WorkSource
from hiremate_ai.contract import (
    ApplicantDetail,
    ApplicantDocument,
    ApplicationContent,
    ContentProject,
    CriterionCategory,
    CriterionType,
    DocumentType,
    PostingContent,
    Verdict,
)

COMPANY_LINE = "주문 조회 API를 Kotlin으로 개발했습니다."
COURSE_LINE = "예약 접수 API를 Kotlin으로 개발했습니다."
COURSE_TITLE = "모임 예약 서비스 (가상 부트캠프 팀 프로젝트)"
PLAIN_LINE = "알림 발송 API를 Kotlin으로 개발했습니다."
PLAIN_TITLE = "알림 발송 서비스"
PERIOD = "가상상사 플랫폼팀 2022.03 ~ 현재"
RESUME = f"""{PERIOD}
- {COMPANY_LINE}

{COURSE_TITLE}
- {COURSE_LINE}

{PLAIN_TITLE}
- {PLAIN_LINE}
"""
COMPANY = WorkSource(place="가상상사", kind="CAREER")
COURSE = WorkSource(place="모임 예약 서비스", kind="NON_CAREER", clue=COURSE_TITLE)
UNCLEAR = WorkSource(place=PLAIN_TITLE, kind="UNKNOWN")

EXTRACTED = ExtractedFacts(
    facts=[
        ExtractedFact(
            kind="EXPERIENCE", statement="주문 API를 개발했다.", evidence=[COMPANY_LINE], experience="가상상사"
        ),
        ExtractedFact(
            kind="PROJECT", statement="예약 API를 개발했다.", evidence=[COURSE_LINE], experience="모임 예약 서비스"
        ),
    ],
    periods=[
        ExtractedPeriod(company="가상상사", role="플랫폼팀", kind="EMPLOYMENT", start="2022-03", evidence=[PERIOD])
    ],
)


def api_criterion(
    *,
    kind: CriterionType = CriterionType.SINGLE,
    partial: str | None = None,
    met: str = "API를 개발했다.",
    text: str = "Kotlin API 개발 경험",
) -> Criterion:
    return Criterion(
        criterion_id="Q-01",
        category=CriterionCategory.QUALIFICATION,
        text=text,
        important=True,
        criterion_type=kind,
        evaluation_rules=EvaluationRules(met=met, partial=partial, unmet="API를 개발한 기록이 없다."),
    )


def met_by(*sources: WorkSource, quotes: tuple[str, ...]) -> CriterionVerdict:
    return verdict("Q-01", "MET", *quotes).model_copy(update={"sources": list(sources)})


async def judged(
    base: ApplicantDetail,
    posting: PostingContent,
    career: str,
    answer: CriterionVerdict,
    criterion: Criterion | None = None,
    content: ApplicationContent | None = None,
) -> CriterionResult:
    """이력서 하나와 항목 하나로 그래프를 돌린 최종 판정."""
    document = ApplicantDocument(type=DocumentType.RESUME, file_id=uuid4(), file_name="", size=1, text=RESUME)
    applicant = base.model_copy(update={"documents": [document], "certificates": None, "content": content})
    chosen = criterion or api_criterion()
    context = ReviewInput(
        applicant=applicant,
        posting=posting.model_copy(update={"career": career, "qualifications": [chosen.text], "preferred": []}),
        criteria=(chosen,),
        criteria_version=CRITERIA_VERSION,
        notes=(),
        input_hash="hash",
        today=TODAY,
    )
    script = Script(extract={"플랫폼팀": EXTRACTED}, verdicts={"Q-01": answer})
    review = await run_review(scripted(script), context)
    [result] = review.criteria
    return result


@pytest.fixture
def applicant(sample_applicants: dict[str, ApplicantDetail]) -> ApplicantDetail:
    return sample_applicants["정유민"]


@pytest.mark.parametrize(
    ("career", "expected"),
    [
        ("경력", True),
        ("경력 3년 이상", True),
        (" 경력 10년 이상 ", True),
        ("신입", False),
        ("경력 무관", False),
        ("경력무관", False),
        ("", False),
        ("신입 \u00b7 경력", False),
        ("경력/신입", False),
    ],
)
def test_only_career_postings_ask_for_career(career: str, expected: bool) -> None:
    assert asks_career(career) is expected


@pytest.mark.parametrize("career", ["경력", "경력 3년 이상"])
async def test_course_work_alone_is_partial_for_a_career_posting(
    applicant: ApplicantDetail, sample_posting: PostingContent, career: str
) -> None:
    result = await judged(applicant, sample_posting, career, met_by(COURSE, quotes=(COURSE_LINE,)))

    assert result.verdict == Verdict.PARTIAL
    assert result.criterion_type == CriterionType.SINGLE
    # 담당자가 왜 부분 충족인지 알 수 있게 근거가 나온 곳을 남긴다
    assert "모임 예약 서비스" in result.reason and "회사 경력" in result.reason
    assert "회사 경력" in result.brief
    assert [quote.sentence for quote in result.quotes] == [COURSE_LINE]


@pytest.mark.parametrize("career", ["신입", "경력 무관", "", "신입 \u00b7 경력"])
async def test_course_work_is_met_when_newcomers_can_apply(
    applicant: ApplicantDetail, sample_posting: PostingContent, career: str
) -> None:
    result = await judged(applicant, sample_posting, career, met_by(COURSE, quotes=(COURSE_LINE,)))

    assert result.verdict == Verdict.MET


async def test_same_work_at_a_company_is_met(applicant: ApplicantDetail, sample_posting: PostingContent) -> None:
    answer = met_by(COURSE, COMPANY, quotes=(COURSE_LINE, COMPANY_LINE))

    assert (await judged(applicant, sample_posting, "경력", answer)).verdict == Verdict.MET


@pytest.mark.parametrize(
    "answer",
    [
        met_by(quotes=(PLAIN_LINE,)),
        met_by(UNCLEAR, quotes=(PLAIN_LINE,)),
        met_by(COURSE, UNCLEAR, quotes=(COURSE_LINE, PLAIN_LINE)),
        # 교육이나 개인 프로젝트라고 적힌 원문을 대지 못하면 비경력으로 단정하지 않는다
        met_by(WorkSource(place=PLAIN_TITLE, kind="NON_CAREER"), quotes=(PLAIN_LINE,)),
        met_by(
            WorkSource(place=PLAIN_TITLE, kind="NON_CAREER", clue="혼자 만든 개인 프로젝트입니다."),
            quotes=(PLAIN_LINE,),
        ),
        # 목록 밖의 답도 비경력으로 보지 않는다
        met_by(WorkSource(place=PLAIN_TITLE, kind="기타", clue=PLAIN_TITLE), quotes=(PLAIN_LINE,)),
    ],
)
async def test_unclear_source_stays_met(
    applicant: ApplicantDetail, sample_posting: PostingContent, answer: CriterionVerdict
) -> None:
    assert (await judged(applicant, sample_posting, "경력", answer)).verdict == Verdict.MET


async def test_company_record_wins_over_the_model_answer(
    applicant: ApplicantDetail, sample_posting: PostingContent
) -> None:
    # 모델이 비경력이라 해도 근거 문장이나 이름이 경력표의 회사 것이면 낮추지 않는다
    by_quote = met_by(COURSE, quotes=(COMPANY_LINE,))
    by_name = met_by(WorkSource(place="가상상사", kind="NON_CAREER", clue=COURSE_TITLE), quotes=(COURSE_LINE,))

    assert (await judged(applicant, sample_posting, "경력", by_quote)).verdict == Verdict.MET
    assert (await judged(applicant, sample_posting, "경력", by_name)).verdict == Verdict.MET


@pytest.mark.parametrize("kind", ["INTERN", "FREELANCE"])
async def test_intern_and_contract_work_is_career(
    applicant: ApplicantDetail, sample_posting: PostingContent, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    # 인턴, 외주, 프리랜서로 한 일은 회사 일이다. 모델이 비경력이라 해도 경력표를 따른다
    monkeypatch.setattr(EXTRACTED.periods[0], "kind", kind)

    result = await judged(applicant, sample_posting, "경력", met_by(COURSE, quotes=(COMPANY_LINE,)))

    assert result.verdict == Verdict.MET


@pytest.mark.parametrize("career", ["신입", "경력 무관", ""])
async def test_practical_line_is_read_like_a_career_posting(
    applicant: ApplicantDetail, sample_posting: PostingContent, career: str
) -> None:
    # 신입도 뽑는 공고라도 '실무 경험'을 묻는 줄은 그 줄만 경력 공고처럼 본다
    practical = api_criterion(text="Kotlin API 개발 실무 경험")
    outside = await judged(applicant, sample_posting, career, met_by(COURSE, quotes=(COURSE_LINE,)), practical)
    inside = await judged(applicant, sample_posting, career, met_by(COMPANY, quotes=(COMPANY_LINE,)), practical)
    unclear = await judged(applicant, sample_posting, career, met_by(UNCLEAR, quotes=(PLAIN_LINE,)), practical)
    staff = api_criterion(text="실무진과 협업한 경험")
    other = await judged(applicant, sample_posting, career, met_by(COURSE, quotes=(COURSE_LINE,)), staff)

    assert [item.verdict for item in (outside, inside, unclear, other)] == [
        Verdict.PARTIAL,
        Verdict.MET,
        Verdict.MET,
        Verdict.MET,
    ]


async def test_company_project_card_is_career(applicant: ApplicantDetail, sample_posting: PostingContent) -> None:
    # 프로젝트 카드의 소속이 다닌 회사면 회사에서 한 일이다
    card = ContentProject(name="모임 예약 서비스", where="가상상사 플랫폼팀", lines=[COURSE_LINE])
    period = {"company": "가상상사", "role": "플랫폼팀", "start": "2022.03", "lines": [COMPANY_LINE]}
    content = ApplicationContent.model_validate(
        {"careers": [period], "projects": [card.model_dump(by_alias=True)], "documents": []}
    )

    result = await judged(applicant, sample_posting, "경력", met_by(COURSE, quotes=(COURSE_LINE,)), content=content)

    assert result.verdict == Verdict.MET


async def test_condition_has_no_partial(applicant: ApplicantDetail, sample_posting: PostingContent) -> None:
    condition = api_criterion(kind=CriterionType.CONDITION)

    result = await judged(applicant, sample_posting, "경력", met_by(COURSE, quotes=(COURSE_LINE,)), condition)

    assert result.verdict == Verdict.MET


@pytest.mark.parametrize(
    "criterion",
    [
        # 담당자가 부분 충족을 따로 정한 줄은 그 문장으로만 가른다
        api_criterion(kind=CriterionType.COMPOSITE, partial="설계만 했으면 부분 충족이다."),
        # 충족 기준이 개인 프로젝트나 교육 과정을 어떻게 볼지 정했으면 그대로 따른다
        api_criterion(met="API를 개발했다. 개인 프로젝트나 교육 과정에서 한 일도 인정한다."),
    ],
)
async def test_confirmed_sentence_is_followed(
    applicant: ApplicantDetail, sample_posting: PostingContent, criterion: Criterion
) -> None:
    result = await judged(applicant, sample_posting, "경력", met_by(COURSE, quotes=(COURSE_LINE,)), criterion)

    assert result.verdict == Verdict.MET


async def test_partial_answer_without_a_sentence_is_settled_by_source(
    applicant: ApplicantDetail, sample_posting: PostingContent
) -> None:
    # 모델이 비경력이라는 이유로 부분 충족을 골라도, 판정은 공고의 경력 구분을 아는 코드가 정한다
    answer = met_by(COURSE, quotes=(COURSE_LINE,)).model_copy(update={"verdict": "PARTIAL"})

    assert (await judged(applicant, sample_posting, "경력", answer)).verdict == Verdict.PARTIAL
    assert (await judged(applicant, sample_posting, "신입", answer)).verdict == Verdict.MET
