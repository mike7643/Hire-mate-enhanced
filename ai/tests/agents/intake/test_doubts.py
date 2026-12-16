from typing import Any

from hiremate_ai.agents.intake.doubts import MAX_DOUBTS, find_doubts
from hiremate_ai.agents.intake.reading import Block, Note, Read
from hiremate_ai.agents.intake.slots import apply_ops
from hiremate_ai.agents.intake.types import FileType, FormSection, FormSpec, IntakeSlots

FORM = FormSpec(
    sections=[
        FormSection(kind="CAREER", enabled=True, required=False, skills=False),
        FormSection(kind="PROJECT", enabled=True, required=False, skills=True),
    ],
    files="OPTIONAL",
)


def read(slots: dict[str, object], notes: list[Note], lines: dict[str, Block] | None = None) -> Read:
    return Read(
        documents=[],
        slots=IntakeSlots.model_validate(slots),
        notes={note.card: note for note in notes},
        lines=lines or {},
    )


def note(card: str, section: str = "projects", document: FileType = "RESUME", **values: Any) -> Note:
    return Note(card=card, section=section, document=document, label="이력서", **values)


def test_same_project_in_both_files_asks_which_period_and_fills_both() -> None:
    given = read(
        {
            "projects": [
                {"id": "c1", "name": "승인 서버", "start": "2022.03", "end": "2022.09", "source": {"kind": "RESUME"}},
                {"id": "c2", "name": "승인서버", "start": "2022.06", "current": True, "source": {"kind": "PORTFOLIO"}},
            ]
        },
        [note("c1"), note("c2", document="PORTFOLIO")],
    )

    (doubt,) = find_doubts(given)

    assert doubt.kind == "PERIOD_CONFLICT"
    assert doubt.text == "승인 서버 기간이 이력서와 포트폴리오에서 달라요. 어느 쪽이 맞나요?"
    assert [option.label for option in doubt.options] == ["이력서: 2022.03 ~ 2022.09", "포트폴리오: 2022.06 ~ 현재"]
    applied = apply_ops(given.slots, [], doubt.options[1].ops, FORM)
    assert [(card.start, card.end, card.current) for card in applied.slots.projects] == [
        ("2022.06", None, True),
        ("2022.06", None, True),
    ]
    assert len(applied.slots.projects) == 2


def test_project_outside_the_same_company_career() -> None:
    given = read(
        {
            "careers": [{"id": "c1", "company": "한빛카드", "start": "2022.03", "end": "2023.02"}],
            "projects": [{"id": "c2", "name": "정산 배치", "where": "한빛카드", "start": "2021.05", "end": "2021.09"}],
        },
        [note("c1", "careers"), note("c2")],
    )

    (doubt,) = find_doubts(given)

    assert doubt.text == "정산 배치 기간(2021.05 ~ 2021.09)이 한빛카드 재직 기간(2022.03 ~ 2023.02) 밖이에요. 맞나요?"
    assert [option.label for option in doubt.options] == ["맞아요", "기간을 비울게요"]


def test_unsure_line_offers_the_other_card() -> None:
    block = Block(5, "결제 API 응답 시간 820ms → 490ms", (2,))
    given = read(
        {
            "careers": [
                {"id": "c1", "company": "한빛정보시스템", "lines": [{"id": "l1", "text": block.text}]},
                {"id": "c2", "company": "다온커머스"},
            ]
        },
        [note("c1", "careers", unsure=[("l1", "다온커머스")]), note("c2", "careers")],
        {"l1": block},
    )

    (doubt,) = find_doubts(given)

    assert doubt.text == "이 줄을 한빛정보시스템 경력에 넣었어요. 맞나요?"
    assert doubt.quote is not None and (doubt.quote.label, doubt.quote.text) == ("이력서 2쪽", block.text)
    assert [option.label for option in doubt.options] == ["맞아요", "다온커머스 경력이에요", "지워 주세요"]
    moved = apply_ops(given.slots, [], doubt.options[1].ops, FORM)
    assert [line.text for line in moved.slots.careers[1].lines] == [block.text]


def test_missing_and_year_only_periods() -> None:
    given = read(
        {
            "careers": [{"id": "c1", "company": "한빛카드", "start": "2021.03"}],
            "projects": [{"id": "c2", "name": "사내 메신저"}],
        },
        [note("c1", "careers"), note("c2", start_year="2019", end_year="2020")],
    )

    doubts = find_doubts(given)

    assert [(doubt.text, [option.label for option in doubt.options]) for doubt in doubts] == [
        ("한빛카드 재직 기간의 끝이 적혀 있지 않아요. 언제까지였나요?", ["지금 다니고 있어요"]),
        ("사내 메신저 시작이 2019년으로만 적혀 있어요. 몇 월부터였나요?", ["2019.01로 둘게요"]),
        ("사내 메신저 끝이 2020년으로만 적혀 있어요. 몇 월까지였나요?", ["2020.12로 둘게요"]),
    ]
    assert doubts[0].free is not None and (doubts[0].free.card, doubts[0].free.field) == ("c1", "end")


def test_at_most_five_in_kind_order() -> None:
    projects: list[dict[str, Any]] = [
        {"id": f"c{number}", "name": f"프로젝트{number}", "start": "2020.01"} for number in range(1, 8)
    ]
    lines = {"l1": Block(1, "한 일", (1,))}
    projects[6]["lines"] = [{"id": "l1", "text": "한 일"}]
    notes = [note(f"c{number}") for number in range(1, 7)] + [note("c7", unsure=[("l1", None)])]

    doubts = find_doubts(read({"projects": projects}, notes, lines))

    assert len(doubts) == MAX_DOUBTS
    assert [doubt.id for doubt in doubts] == ["d1", "d2", "d3", "d4", "d5"]
    assert doubts[0].kind == "LINE_OWNER"
    assert {doubt.kind for doubt in doubts[1:]} == {"PERIOD_MISSING"}


def test_period_conflict_is_asked_between_a_portfolio_and_an_experience_statement() -> None:
    slots: dict[str, object] = {
        "projects": [
            {"id": "c1", "name": "별빛", "start": "2024.01", "end": "2024.03"},
            {"id": "c2", "name": "별빛", "start": "2024.01", "end": "2024.05"},
        ]
    }

    doubts = find_doubts(read(slots, [note("c1", document="PORTFOLIO"), note("c2", document="EXPERIENCE")]))

    assert doubts[0].kind == "PERIOD_CONFLICT"
    assert "포트폴리오와 경험기술서에서" in doubts[0].text
    assert doubts[0].options[1].label == "경험기술서: 2024.01 ~ 2024.05"
