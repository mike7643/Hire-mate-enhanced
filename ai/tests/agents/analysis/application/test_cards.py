import json
from datetime import date
from pathlib import Path

from hiremate_ai.agents.analysis.application.cards import (
    SKILL_PREFIX,
    activity_title,
    card_digest,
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
    ContentActivity,
    ContentCareer,
    ContentCertificate,
    ContentDocument,
    ContentEducation,
    ContentLanguage,
    ContentPage,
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
    assert activity_title(detail.content.activities[0]) in texts[DocumentType.RESUME]


def test_period_needs_a_start() -> None:
    assert card_period(None, "2024.06", "진행 중") is None
    assert card_period("2024.01", None, "진행 중") == "2024.01 ~ 진행 중"
    assert card_title("이름", None, "", card_period(None, None, "진행 중")) == "이름"


def test_unsourced_project_goes_to_portfolio() -> None:
    project = ContentProject(name="개인 프로젝트", source=None)
    assert drawn_on(project, ApplicationContent()) is DocumentType.PORTFOLIO
    chat = project.model_copy(update={"source": CardSource(kind="CHAT")})
    assert drawn_on(chat, ApplicationContent()) is DocumentType.PORTFOLIO
    resume = project.model_copy(update={"source": CardSource(kind="RESUME", pages=[1])})
    assert drawn_on(resume, ApplicationContent()) is DocumentType.RESUME


def test_cards_move_to_the_resume_when_the_file_is_a_page_document() -> None:
    content = ApplicationContent(
        documents=[ContentDocument(type="PORTFOLIO", pages=[ContentPage(number=1, text="글")])]
    )
    added = ContentProject(name="개인 프로젝트", lines=["주문 API를 만들었습니다."])
    experience = ContentProject(name="정산", source=CardSource(kind="EXPERIENCE", pages=[1]))
    blank = ApplicationContent(documents=[ContentDocument(type="PORTFOLIO", pages=[ContentPage(number=1, text=" ")])])

    assert drawn_on(added, content) is DocumentType.RESUME
    assert drawn_on(experience, content) is DocumentType.EXPERIENCE
    assert drawn_on(added, blank) is DocumentType.PORTFOLIO
    moved = content.model_copy(update={"projects": [added]})
    assert [fact.statement for fact in card_facts(moved, DocumentType.RESUME).facts] == added.lines


def test_awards_are_listed_in_the_resume_but_are_not_facts() -> None:
    detail = _sample()
    assert detail.content is not None

    digest = card_digest(_document(detail, DocumentType.RESUME), detail.content)

    assert digest is not None
    [section] = [section for section in digest.sections if section.title == "수상"]
    assert (section.rows[0].title, section.rows[0].cells) == (
        "가상 해커톤 대상",
        ["2024.05", "가상 협회", "주문 챗봇을 만들었습니다."],
    )
    facts = card_facts(detail.content, DocumentType.RESUME)
    assert all("챗봇" not in fact.statement for fact in facts.facts)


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


def test_portfolio_digest_from_cards() -> None:
    detail = _sample()
    assert detail.content is not None
    project = detail.content.projects[0]

    digest = card_digest(_document(detail, DocumentType.PORTFOLIO), detail.content)

    assert digest is not None and digest.document is DocumentType.PORTFOLIO
    [section] = digest.sections
    assert (section.title, section.layout, section.columns) == ("프로젝트", "cards", ["기간", "소속", "내용"])
    [row] = section.rows
    assert (row.title, row.tags) == ("정산 배치 개편", ["Kafka"])
    assert row.cells == ["2024.01 ~ 2024.06", "한빛카드", project.lines[0]]
    assert [quote.sentence for quote in row.quotes] == project.lines


def test_resume_digest_from_cards() -> None:
    detail = _sample()
    assert detail.content is not None
    content = detail.content.model_copy(
        update={"certificates": [ContentCertificate(name="정보처리기사", date="2020.11")]}
    )

    digest = card_digest(_document(detail, DocumentType.RESUME), content)

    assert digest is not None
    careers = digest.sections[0]
    assert (careers.title, careers.columns) == ("경력", ["기간", "소속 · 역할", "주요 업무"])
    assert careers.rows[0].cells == [
        "2022.03 ~ 재직 중",
        card_title("한빛카드", "결제플랫폼팀"),
        detail.content.careers[0].lines[0],
    ]
    # 포트폴리오에 그린 프로젝트는 이력서 정리에 넣지 않는다. 자격은 지원자가 제출한 칸 그대로 보인다
    assert [section.title for section in digest.sections] == ["경력", "교육, 활동", "수상", "기술 · 자격", "어학"]
    assert digest.sections[3].items == ["정보처리기사 (2020.11)"]
    assert digest.sections[4].items == ["TOEIC 900 (2025.03)"]


def test_card_without_quotable_line_is_dropped() -> None:
    detail = _sample()
    ghost = ContentCareer(company="서류에 없는 회사", start="2019.01", end="2019.12")
    content = ApplicationContent(careers=[ghost])

    assert card_digest(_document(detail, DocumentType.RESUME), content) is None


def test_card_without_lines_uses_its_title() -> None:
    career = ContentCareer(company="한빛카드", role="결제플랫폼팀", start="2022.03")
    document = ApplicantDocument(
        type=DocumentType.RESUME,
        file_id=None,
        file_name="이력서",
        size=0,
        text="이력서\n경력\n한빛카드 · 결제플랫폼팀 · 2022.03 ~ 재직 중",
    )

    digest = card_digest(document, ApplicationContent(careers=[career]))

    assert digest is not None
    [row] = digest.sections[0].rows
    assert row.cells == ["2022.03 ~ 재직 중", "한빛카드 · 결제플랫폼팀", ""]
    assert [quote.sentence for quote in row.quotes] == ["한빛카드 · 결제플랫폼팀 · 2022.03 ~ 재직 중"]


def test_intern_and_freelance_cards_are_not_employment() -> None:
    content = ApplicationContent(
        careers=[
            ContentCareer(company="한빛페이", role="백엔드 인턴", start="2023.01", end="2023.06"),
            ContentCareer(company="개인", role="프리랜서 개발", start="2023.07", end="2023.12"),
            ContentCareer(company="Hanbit", role="Software Engineering Intern", start="2024.01", end="2024.02"),
            ContentCareer(company="한빛카드", role="결제플랫폼팀", start="2024.03"),
        ]
    )

    kinds = [period.kind for period in card_facts(content, DocumentType.RESUME).periods]

    assert kinds == ["INTERN", "FREELANCE", "INTERN", "EMPLOYMENT"]


def test_blind_card_digest_drops_education_terms() -> None:
    detail = _sample()
    assert detail.content is not None
    project = detail.content.projects[0].model_copy(update={"lines": ["석사 과정에서 추천 모델을 연구했다"]})
    content = detail.content.model_copy(
        update={
            "projects": [project],
            "certificates": [ContentCertificate(name="학점은행제 학사"), ContentCertificate(name="정보처리기사")],
            "languages": [ContentLanguage(name="학사 영어시험", score="1급"), ContentLanguage(name="OPIc", score="IH")],
        }
    )
    portfolio = _document(detail, DocumentType.PORTFOLIO)
    portfolio = portfolio.model_copy(
        update={"text": portfolio.text.replace(detail.content.projects[0].lines[0], project.lines[0])}
    )

    assert card_digest(portfolio, content, blind=True) is None
    assert card_digest(portfolio, content) is not None
    resume = card_digest(_document(detail, DocumentType.RESUME), content, blind=True)
    assert resume is not None
    assert [section.items for section in resume.sections[-2:]] == [["정보처리기사"], ["OPIc IH"]]


def test_activity_title_shows_one_month_for_a_single_date() -> None:
    award = ContentActivity(name="가상 우수상", where="가상 교육원", start="2025.08", end="2025.08")
    assert activity_title(award) == card_title("가상 우수상", "가상 교육원", "2025.08")
    ongoing = ContentActivity(name="가상 동아리", start="2025.03")
    assert activity_title(ongoing) == card_title("가상 동아리", "2025.03 ~ 진행 중")


def test_language_cards_make_no_facts() -> None:
    content = ApplicationContent(languages=[ContentLanguage(name="TOEIC", score="900", date="2025.03")])

    facts = card_facts(content, DocumentType.RESUME)

    assert (facts.facts, facts.periods) == ([], [])


def test_activity_cards_make_no_facts() -> None:
    content = ApplicationContent(
        activities=[ContentActivity(name="가상 백엔드 과정", start="2025.01", end="2025.06", lines=["주문 API 개발"])]
    )

    facts = card_facts(content, DocumentType.RESUME)

    assert (facts.facts, facts.periods) == ([], [])


def test_digest_lists_activities() -> None:
    detail = _sample()
    assert detail.content is not None
    activity = detail.content.activities[0]

    digest = card_digest(_document(detail, DocumentType.RESUME), detail.content)

    assert digest is not None
    section = next(section for section in digest.sections if section.title == "교육, 활동")
    [row] = section.rows
    assert row.title == activity.name
    assert row.cells == ["2025.01 ~ 2025.06", "가상 교육원", activity.lines[0]]
    assert [quote.sentence for quote in row.quotes] == [activity.lines[0]]


def test_blind_digest_drops_school_activity() -> None:
    detail = _sample()
    assert detail.content is not None
    school = detail.content.activities[0].model_copy(update={"where": "가상대학교"})
    content = detail.content.model_copy(update={"activities": [school]})
    resume = _document(detail, DocumentType.RESUME)
    resume = resume.model_copy(update={"text": resume.text.replace("가상 교육원", "가상대학교")})

    blind = card_digest(resume, content, blind=True)

    assert blind is not None and "교육, 활동" not in [section.title for section in blind.sections]
    shown = card_digest(resume, content)
    assert shown is not None and "교육, 활동" in [section.title for section in shown.sections]
