import json
from pathlib import Path

from hiremate_ai.agents.analysis.application.cards import SKILL_PREFIX, card_period, card_title, drawn_on
from hiremate_ai.contract import ApplicantDetail, CardSource, ContentProject, DocumentType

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
