"""지원서 카드를 서류 글로 그리는 규칙.

backend `apply.StructuredDocuments`가 카드를 이력서, 포트폴리오, 자기소개서 서류로 그릴 때와 같은 규칙이다.
분석 Agent는 카드 줄을 근거 문장으로 쓰고, 그 문장은 backend가 그린 서류 글에 그대로 있어야 한다.
backend 규칙을 바꾸면 여기와 `contract/ApplicantDetail.json`도 함께 고친다.
"""

from hiremate_ai.agents.analysis.application.extract import ExtractedFact, ExtractedFacts, ExtractedPeriod
from hiremate_ai.contract import ApplicationContent, ContentProject, DocumentType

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


def drawn_on(project: ContentProject) -> DocumentType:
    """프로젝트 카드가 그려지는 서류. 이력서에서 읽은 카드만 이력서, 그 밖(출처 없음 포함)은 포트폴리오다."""
    if project.source is not None and project.source.kind == "RESUME":
        return DocumentType.RESUME
    return DocumentType.PORTFOLIO


def card_facts(content: ApplicationContent, document_type: DocumentType) -> ExtractedFacts:
    """그 서류에 그려진 카드로 만든 사실과 기간. 모델을 부르지 않는다.

    카드 줄 하나가 사실 하나이고 근거 문장은 그 줄이다. 경력 줄은 회사, 프로젝트 줄은 프로젝트에 속한다.
    프로젝트 기술은 기술 줄을 근거로 한 기술 사실이 된다. 기간은 카드 제목(이름, 기간)을 근거로 한다.
    한 일의 종류와 업무 분야는 비운다. 자격 카드는 서류에 그려지지 않아(지원서의 자격 칸) 사실로 만들지 않는다.
    문항 답(자기소개서)은 카드가 아니라 글이라 여기서 다루지 않는다.
    """
    facts: list[ExtractedFact] = []
    periods: list[ExtractedPeriod] = []
    if document_type == DocumentType.RESUME:
        for career in content.careers:
            title = card_title(career.company, career.role, card_period(career.start, career.end, "재직 중"))
            facts += _line_facts(career.lines, "EXPERIENCE", career.company, [])
            periods += _period(career.company, career.role or "", "EMPLOYMENT", career.start, career.end, title)
    projects = [project for project in content.projects if drawn_on(project) == document_type]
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
