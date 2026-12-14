import json
from datetime import date
from pathlib import Path

from hiremate_ai.agents.analysis.application.cards import (
    SKILL_PREFIX,
    card_facts,
    card_period,
    card_title,
    drawn_on,
)
from hiremate_ai.agents.analysis.application.extract import merge
from hiremate_ai.contract import (
    ApplicantDetail,
    ApplicantDocument,
    ApplicationContent,
    CardSource,
    ContentEducation,
    ContentProject,
    DocumentType,
)

SAMPLE = Path(__file__).resolve().parents[5] / "contract" / "ApplicantDetail.json"


def _sample() -> ApplicantDetail:
    return ApplicantDetail.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def test_titles_match_contract_sample() -> None:
    # backend가 카드로 그린 서류 글과 같은 규칙이어야 근거 문장이 원문에서 찾아진다
    detail = _sample()
    assert detail.content is not None
    texts = {document.type: document.text for document in detail.documents}
    career = detail.content.careers[0]
    project = detail.content.projects[0]

    career_title = card_title(career.company, career.role, card_period(career.start, career.end, "재직 중"))
    project_title = card_title(project.name, card_period(project.start, project.end, "진행 중"))

    assert career_title == "한빛카드 · 결제플랫폼팀 · 2022.03 ~ 재직 중"
    assert career_title in texts[DocumentType.RESUME]
    assert project_title in texts[DocumentType.PORTFOLIO]
    assert SKILL_PREFIX + ", ".join(project.skills) in texts[DocumentType.PORTFOLIO]


def test_period_needs_a_start() -> None:
    assert card_period(None, "2024.06", "진행 중") is None
    assert card_period("2024.01", None, "진행 중") == "2024.01 ~ 진행 중"
    assert card_title("이름", None, "", card_period(None, None, "진행 중")) == "이름"


def test_unsourced_project_goes_to_portfolio() -> None:
    project = ContentProject(name="개인 프로젝트", source=None)
    assert drawn_on(project) is DocumentType.PORTFOLIO
    chat = project.model_copy(update={"source": CardSource(kind="CHAT")})
    assert drawn_on(chat) is DocumentType.PORTFOLIO
    resume = project.model_copy(update={"source": CardSource(kind="RESUME", pages=[1])})
    assert drawn_on(resume) is DocumentType.RESUME


def _document(detail: ApplicantDetail, kind: DocumentType) -> ApplicantDocument:
    return next(document for document in detail.documents if document.type == kind)


def test_card_lines_become_facts() -> None:
    detail = _sample()
    assert detail.content is not None
    line = detail.content.projects[0].lines[0]

    extracted = card_facts(detail.content, DocumentType.PORTFOLIO)

    [fact] = [fact for fact in extracted.facts if fact.statement == line]
    assert fact.evidence == [line]
    assert (fact.kind, fact.experience, fact.action, fact.domains) == ("PROJECT", "정산 배치 개편", "", [])
    assert fact.skills == ["Kafka"]
    # 이력서 카드는 포트폴리오 서류에서 읽지 않는다
    assert all(fact.experience != "한빛카드" for fact in extracted.facts)


def test_card_skills_become_facts() -> None:
    detail = _sample()
    assert detail.content is not None

    extracted = card_facts(detail.content, DocumentType.PORTFOLIO)

    [skill] = [fact for fact in extracted.facts if fact.kind == "SKILL"]
    assert (skill.statement, skill.evidence, skill.skills) == ("Kafka", [SKILL_PREFIX + "Kafka"], ["Kafka"])


def test_card_periods() -> None:
    detail = _sample()
    assert detail.content is not None
    no_start = ContentProject(name="날짜 없는 프로젝트", lines=["무언가 만들었다"])
    content = detail.content.model_copy(update={"projects": [*detail.content.projects, no_start]})

    resume = card_facts(content, DocumentType.RESUME)
    portfolio = card_facts(content, DocumentType.PORTFOLIO)

    [employment] = resume.periods
    assert (employment.company, employment.role, employment.kind) == ("한빛카드", "결제플랫폼팀", "EMPLOYMENT")
    assert (employment.start, employment.end) == ("2022-03", None)
    assert employment.evidence == ["한빛카드 · 결제플랫폼팀 · 2022.03 ~ 재직 중"]
    [project] = portfolio.periods
    assert (project.company, project.kind, project.start, project.end) == (
        "정산 배치 개편",
        "PROJECT",
        "2024-01",
        "2024-06",
    )


def test_education_cards_are_resume_periods() -> None:
    content = ApplicationContent(
        education=[ContentEducation(school="한빛대학교", major="컴퓨터공학", start="2014.03", end="2018.02")]
    )

    [period] = card_facts(content, DocumentType.RESUME).periods

    assert (period.company, period.role, period.kind) == ("한빛대학교", "컴퓨터공학", "EDUCATION")
    assert period.evidence == ["한빛대학교 · 컴퓨터공학 · 2014.03 ~ 2018.02"]


def test_merge_keeps_card_facts() -> None:
    detail = _sample()
    assert detail.content is not None
    documents = [_document(detail, DocumentType.RESUME), _document(detail, DocumentType.PORTFOLIO)]
    extracted = [card_facts(detail.content, document.type) for document in documents]

    facts, periods = merge(documents, extracted, date(2026, 12, 14))

    lines = [*detail.content.careers[0].lines, *detail.content.projects[0].lines]
    assert [fact.statement for fact in facts if fact.kind != "SKILL"] == lines
    assert {fact.experience for fact in facts} == {"한빛카드", "정산 배치 개편"}
    assert [(period.company, period.kind) for period in periods] == [
        ("한빛카드", "EMPLOYMENT"),
        ("정산 배치 개편", "PROJECT"),
    ]
    assert periods[0].months is not None and periods[0].months > 50
