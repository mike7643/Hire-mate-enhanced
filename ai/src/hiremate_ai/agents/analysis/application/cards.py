"""지원서 카드를 서류 글로 그리는 규칙.

backend `apply.StructuredDocuments`가 카드를 이력서, 포트폴리오, 경험기술서, 자기소개서 서류로 그릴 때와 같은 규칙이다.
분석 Agent는 카드 줄을 근거 문장으로 쓰고, 그 문장은 backend가 그린 서류 글에 그대로 있어야 한다.
backend 규칙을 바꾸면 여기와 `contract/ApplicantDetail.json`도 함께 고친다.
"""

from collections.abc import Sequence

from hiremate_ai.agents.analysis.application.digest import CAREER_COLUMNS, EXPERIENCE_COLUMNS
from hiremate_ai.agents.analysis.application.extract import (
    ExtractedFact,
    ExtractedFacts,
    ExtractedPeriod,
    quotes_in,
)
from hiremate_ai.agents.analysis.application.types import DigestRow, DigestSection, DocumentDigest
from hiremate_ai.agents.guardrails import education_term
from hiremate_ai.contract import (
    ApplicantDocument,
    ApplicationContent,
    ContentActivity,
    ContentAward,
    ContentProject,
    DocumentType,
)

# 포트폴리오 카드 정리의 칸. 지원자가 쓴 카드 칸을 그대로 옮긴다 (모델이 문제, 해결, 성과로 나누지 않는다)
CARD_PROJECT_COLUMNS = ["기간", "소속", "내용"]
ACTIVITY_COLUMNS = ["기간", "기관", "내용"]
ACTIVITY_SECTION = "교육, 활동"
AWARD_COLUMNS = ["시기", "기관", "내용"]
AWARD_SECTION = "수상"
LANGUAGE_SECTION = "어학"

TITLE_SEPARATOR = " · "
SKILL_PREFIX = "기술 · 도구: "


def card_title(*parts: str | None) -> str:
    """빈 값을 빼고 잇는 카드 제목 (회사 · 역할 · 기간 등)."""
    return TITLE_SEPARATOR.join(part for part in parts if part and part.strip())


def card_period(start: str | None, end: str | None, ongoing: str) -> str | None:
    """'시작 ~ 끝' 기간 글. 끝이 비면 ongoing(재직 중, 진행 중, 재학 중)이다. 시작이 없으면 그리지 않는다."""
    if not start or not start.strip():
        return None
    return f"{start} ~ {end if end and end.strip() else ongoing}"


def activity_period(activity: ContentActivity) -> str | None:
    """교육, 활동 카드의 기간 글. 시작과 끝이 같은 카드(수상 등)는 그 달만 적는다."""
    if activity.start and activity.start.strip() and activity.start == activity.end:
        return activity.start
    return card_period(activity.start, activity.end, "진행 중")


def activity_title(activity: ContentActivity) -> str:
    """backend가 이력서에 그리는 교육, 활동 카드 제목 (이름, 기관, 기간)."""
    return card_title(activity.name, activity.where, activity_period(activity))


def award_title(award: ContentAward) -> str:
    """backend가 이력서에 그리는 수상 카드 제목 (이름, 기관, 시기)."""
    return card_title(award.name, award.where, award.date)


def has_pages(content: ApplicationContent, document_type: DocumentType) -> bool:
    """그 서류를 카드가 아니라 쪽 문서로 냈는가. backend `ApplicationContent.document`와 같다."""
    return any(
        document.type == document_type and any(page.text.strip() for page in document.pages)
        for document in content.documents
    )


def drawn_on(project: ContentProject, content: ApplicationContent) -> DocumentType:
    """프로젝트 카드가 그려지는 서류. 이력서와 경험기술서에서 읽은 카드는 그 서류, 그 밖(출처 없음 포함)은
    포트폴리오다. 그 서류를 쪽 문서로 냈으면 카드는 이력서에 그린다."""
    kind = DocumentType.PORTFOLIO
    if project.source is not None and project.source.kind in ("RESUME", "EXPERIENCE"):
        kind = DocumentType(project.source.kind)
    return DocumentType.RESUME if has_pages(content, kind) else kind


def card_facts(content: ApplicationContent, document_type: DocumentType) -> ExtractedFacts:
    """그 서류에 그려진 카드로 만든 사실과 기간. 모델을 부르지 않는다.

    카드 줄 하나가 사실 하나이고 근거 문장은 그 줄이다. 경력 줄은 회사, 프로젝트 줄은 프로젝트에 속한다.
    프로젝트 기술은 기술 줄을 근거로 한 기술 사실이 된다. 기간은 카드 제목(이름, 기간)을 근거로 한다.
    한 일의 종류와 업무 분야는 비운다. 자격, 어학 카드는 서류에 그려지지 않아 사실로 만들지 않는다.
    교육, 활동과 수상 카드는 이력서에 그려지지만 사실과 기간(경력 연수)에는 쓰지 않는다.
    문항 답(자기소개서)은 카드가 아니라 글이라 여기서 다루지 않는다.
    """
    facts: list[ExtractedFact] = []
    periods: list[ExtractedPeriod] = []
    if document_type == DocumentType.RESUME:
        for career in content.careers:
            title = card_title(career.company, career.role, card_period(career.start, career.end, "재직 중"))
            facts += _line_facts(career.lines, "EXPERIENCE", career.company, [])
            kind = _career_kind(career.role, career.company)
            periods += _period(career.company, career.role or "", kind, career.start, career.end, title)
    projects = [project for project in content.projects if drawn_on(project, content) == document_type]
    for project in projects:
        title = card_title(project.name, card_period(project.start, project.end, "진행 중"))
        facts += _line_facts(project.lines, "PROJECT", project.name, project.skills)
        skills = [skill for skill in project.skills if skill.strip()]
        if skills:
            line = SKILL_PREFIX + ", ".join(project.skills)
            facts += [
                ExtractedFact(kind="SKILL", statement=skill, evidence=[line], experience=project.name, skills=[skill])
                for skill in skills
            ]
        periods += _period(project.name, "", "PROJECT", project.start, project.end, title)
    if document_type == DocumentType.RESUME:
        for entry in content.education:
            title = card_title(entry.school, entry.major, entry.degree, card_period(entry.start, entry.end, "재학 중"))
            periods += _period(entry.school, entry.major or "", "EDUCATION", entry.start, entry.end, title)
    return ExtractedFacts(facts=facts, periods=periods)


def _career_kind(*texts: str | None) -> str:
    """경력 카드의 근무 종류. 인턴과 프리랜서는 경력 연수에 세지 않으므로(career.py) 카드에 적힌 말로 가린다.
    지원서 경력 칸은 근무 종류를 따로 받지 않는다."""
    text = " ".join(text for text in texts if text).casefold()
    if "인턴" in text or "intern" in text:
        return "INTERN"
    if "프리랜서" in text or "freelanc" in text:
        return "FREELANCE"
    return "EMPLOYMENT"


def _line_facts(lines: list[str], kind: str, experience: str, skills: list[str]) -> list[ExtractedFact]:
    return [
        ExtractedFact(kind=kind, statement=line, evidence=[line], experience=experience, skills=list(skills))
        for line in lines
        if line.strip()
    ]


def _period(name: str, role: str, kind: str, start: str | None, end: str | None, title: str) -> list[ExtractedPeriod]:
    """시작이 없는 카드는 기간이 없다. 날짜는 YYYY.MM을 YYYY-MM으로 바꾼다."""
    if not start or not start.strip():
        return []
    return [
        ExtractedPeriod(
            company=name,
            role=role,
            kind=kind,
            start=start.replace(".", "-"),
            end=end.replace(".", "-") if end and end.strip() else None,
            evidence=[title],
        )
    ]


def card_digest(
    document: ApplicantDocument, content: ApplicationContent, *, blind: bool = False
) -> DocumentDigest | None:
    """그 서류에 그려진 카드로 만든 정리 보기. 모델을 부르지 않고 카드 칸을 그대로 옮긴다.

    행마다 카드 줄(줄이 없으면 카드 제목)을 서류 글에서 찾아 근거로 붙이고, 찾지 못한 카드는 뺀다 (규칙 7).
    블라인드 채용(blind)이면 모델 정리(digest.py)처럼 학력이 드러나는 행과 자격, 어학은 뺀다. backend는 학교 이름과
    학점만 가리고 학위 같은 낱말은 남기기 때문이다. 그릴 카드가 없으면 None이다.
    """
    projects = [project for project in content.projects if drawn_on(project, content) == document.type]
    sections: list[DigestSection] = []
    if document.type in (DocumentType.PORTFOLIO, DocumentType.EXPERIENCE):
        rows = [
            row
            for project in projects
            if (
                row := _card_row(
                    document,
                    project.name,
                    [
                        card_period(project.start, project.end, "진행 중") or "",
                        card_title(project.where, f"인원 {project.team}" if project.team else None),
                        "\n".join(project.lines),
                    ],
                    project.lines,
                    card_title(project.name, card_period(project.start, project.end, "진행 중")),
                    blind=blind,
                    tags=project.skills,
                )
            )
        ]
        if rows:
            sections.append(DigestSection(title="프로젝트", layout="cards", columns=CARD_PROJECT_COLUMNS, rows=rows))
    elif document.type == DocumentType.RESUME:
        careers = [
            row
            for career in content.careers
            if (
                row := _card_row(
                    document,
                    "",
                    [
                        card_period(career.start, career.end, "재직 중") or "",
                        card_title(career.company, career.role),
                        "\n".join(career.lines),
                    ],
                    career.lines,
                    card_title(career.company, career.role, card_period(career.start, career.end, "재직 중")),
                    blind=blind,
                )
            )
        ]
        experiences = [
            row
            for project in projects
            if (
                row := _card_row(
                    document,
                    "",
                    [project.name, "\n".join(project.lines), ""],
                    project.lines,
                    card_title(project.name, card_period(project.start, project.end, "진행 중")),
                    blind=blind,
                )
            )
        ]
        skills = list(dict.fromkeys(skill.strip() for project in projects for skill in project.skills if skill.strip()))
        certificates = [
            f"{certificate.name} ({certificate.date})" if certificate.date else certificate.name
            for certificate in content.certificates
            if certificate.name.strip() and not (blind and education_term(certificate.name))
        ]
        exams = [(" ".join(filter(None, [item.name, item.score])), item.date) for item in content.languages]
        languages = [
            f"{exam} ({taken})" if taken else exam
            for exam, taken in exams
            if exam.strip() and not (blind and education_term(exam))
        ]
        if careers:
            sections.append(DigestSection(title="경력", columns=CAREER_COLUMNS, rows=careers))
        activities = [
            row
            for activity in content.activities
            if (
                row := _card_row(
                    document,
                    activity.name,
                    [activity_period(activity) or "", activity.where or "", "\n".join(activity.lines)],
                    activity.lines,
                    activity_title(activity),
                    blind=blind,
                )
            )
        ]
        if experiences:
            sections.append(DigestSection(title="주요 경험", columns=EXPERIENCE_COLUMNS, rows=experiences))
        if activities:
            sections.append(DigestSection(title=ACTIVITY_SECTION, columns=ACTIVITY_COLUMNS, rows=activities))
        awards = [
            row
            for award in content.awards
            if (
                row := _card_row(
                    document,
                    award.name,
                    [award.date or "", award.where or "", "\n".join(award.lines)],
                    award.lines,
                    award_title(award),
                    blind=blind,
                )
            )
        ]
        if awards:
            sections.append(DigestSection(title=AWARD_SECTION, columns=AWARD_COLUMNS, rows=awards))
        if skills or certificates:
            sections.append(DigestSection(title="기술 · 자격", tags=skills, items=list(dict.fromkeys(certificates))))
        if languages:
            sections.append(DigestSection(title=LANGUAGE_SECTION, items=list(dict.fromkeys(languages))))
    return DocumentDigest(document=document.type, sections=sections) if sections else None


def _card_row(
    document: ApplicantDocument,
    title: str,
    cells: list[str],
    lines: Sequence[str],
    card: str,
    *,
    blind: bool,
    tags: Sequence[str] = (),
) -> DigestRow | None:
    quotes = quotes_in([document], [line for line in lines if line.strip()] or [card])
    if not quotes:
        return None
    if blind and (education_term(" ".join([title, *cells])) or any(education_term(quote.sentence) for quote in quotes)):
        return None
    return DigestRow(
        title=title,
        cells=cells,
        tags=list(dict.fromkeys(tag.strip() for tag in tags if tag.strip())),
        quotes=quotes[:2],
    )
