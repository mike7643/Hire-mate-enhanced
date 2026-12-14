"""지원서 카드를 서류 글로 그리는 규칙.

backend `apply.StructuredDocuments`가 카드를 이력서, 포트폴리오, 자기소개서 서류로 그릴 때와 같은 규칙이다.
분석 Agent는 카드 줄을 근거 문장으로 쓰고, 그 문장은 backend가 그린 서류 글에 그대로 있어야 한다.
backend 규칙을 바꾸면 여기와 `contract/ApplicantDetail.json`도 함께 고친다.
"""

from hiremate_ai.contract import ContentProject, DocumentType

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
