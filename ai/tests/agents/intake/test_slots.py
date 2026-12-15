from hiremate_ai.agents.intake.slots import apply_ops, same_letters
from hiremate_ai.agents.intake.types import (
    Activity,
    CompanyQuestion,
    FormSection,
    FormSpec,
    IntakeAnswer,
    IntakeOp,
    IntakeSlots,
)


def form(*, skills: bool = True, education: bool = True, activity: bool = True) -> FormSpec:
    return FormSpec(
        sections=[
            FormSection(kind="CAREER", enabled=True, required=False, skills=False),
            FormSection(kind="PROJECT", enabled=True, required=False, skills=skills),
            FormSection(kind="EDUCATION", enabled=education, required=False, skills=False),
            FormSection(kind="ACTIVITY", enabled=activity, required=False, skills=False),
            FormSection(kind="CERTIFICATE", enabled=True, required=False, skills=False),
        ],
        files="OPTIONAL",
        questions=[CompanyQuestion(id="q1", text="지원 동기", max_length=20)],
    )


def slots() -> IntakeSlots:
    return IntakeSlots.model_validate(
        {
            "careers": [
                {
                    "id": "c1",
                    "company": "한빛카드",
                    "start": "2022.03",
                    "lines": [{"id": "l1", "text": "결제 API 개발"}],
                },
                {"id": "c2", "company": "다온커머스", "start": "2019.01", "end": "2022.02"},
            ],
            "projects": [{"id": "c3", "name": "정산 배치 개선", "skills": ["Java"]}],
        }
    )


def test_set_checks_period_format_and_order() -> None:
    applied = apply_ops(
        slots(),
        [],
        [
            IntakeOp(op="set", card="c1", field="end", value="2023-01"),
            IntakeOp(op="set", card="c1", field="end", value="2021.12"),
            IntakeOp(op="set", card="c1", field="end", value="2024.06"),
        ],
        form(),
    )
    assert [op.value for op in applied.ops] == ["2024.06"]
    assert applied.slots.careers[0].end == "2024.06"


def test_current_clears_end_and_end_clears_current() -> None:
    applied = apply_ops(slots(), [], [IntakeOp(op="setCurrent", card="c2", current=True)], form())
    assert (applied.slots.careers[1].current, applied.slots.careers[1].end) == (True, None)
    again = apply_ops(applied.slots, [], [IntakeOp(op="set", card="c2", field="end", value="2022.02")], form())
    assert (again.slots.careers[1].current, again.slots.careers[1].end) == (False, "2022.02")


def test_the_name_field_cannot_be_emptied() -> None:
    applied = apply_ops(slots(), [], [IntakeOp(op="set", card="c1", field="company", value=" ")], form())
    assert applied.ops == []


def test_move_line_between_cards() -> None:
    applied = apply_ops(slots(), [], [IntakeOp(op="moveLine", card="c1", line="l1", to="c3")], form())
    assert applied.slots.careers[0].lines == []
    assert [line.text for line in applied.slots.projects[0].lines] == ["결제 API 개발"]


def test_cards_in_disabled_sections_are_not_added() -> None:
    op = IntakeOp(op="addCard", education={"id": "c9", "school": "한빛대학교"})
    assert apply_ops(slots(), [], [op], form(education=False)).ops == []
    assert apply_ops(slots(), [], [op], form()).slots.education[0].school == "한빛대학교"


def test_added_card_needs_unused_ids() -> None:
    op = IntakeOp(op="addCard", project={"id": "c9", "name": "새 프로젝트", "lines": [{"id": "l1", "text": "중복"}]})
    assert apply_ops(slots(), [], [op], form()).ops == []


def test_skills_follow_the_form() -> None:
    op = IntakeOp(op="addSkill", card="c3", skill="Kafka")
    assert apply_ops(slots(), [], [op], form(skills=False)).ops == []
    assert apply_ops(slots(), [], [op], form()).slots.projects[0].skills == ["Java", "Kafka"]
    same = IntakeOp(op="addSkill", card="c3", skill="java")
    assert apply_ops(slots(), [], [same], form()).ops == []


def test_answer_respects_question_length() -> None:
    answers = [IntakeAnswer(question_id="q1", text="원래 답")]
    too_long = IntakeOp(op="setAnswer", question_id="q1", text="가" * 21)
    unknown = IntakeOp(op="setAnswer", question_id="q9", text="답")
    fits = IntakeOp(op="setAnswer", question_id="q1", text="결제를 좋아해서")
    applied = apply_ops(slots(), answers, [too_long, unknown, fits], form())
    assert applied.ops == [fits]
    assert applied.answers == [IntakeAnswer(question_id="q1", text="결제를 좋아해서")]


def test_same_letters_ignores_only_spacing() -> None:
    assert same_letters("R edis 분산락", "Redis  분산락")
    assert not same_letters("Redis", "redis")
    assert not same_letters("Redis 락", "Redis 잠금")


def test_activity_cards_take_lines_and_follow_the_form() -> None:
    card = Activity(id="c9", name="가상 백엔드 과정", where="가상 교육원", start="2025.01", end="2025.06")
    added = apply_ops(
        slots(),
        [],
        [
            IntakeOp(op="addCard", activity=card),
            IntakeOp(op="addLine", card="c9", line="l9", text="주문 API 개발"),
            IntakeOp(op="setLine", card="c9", line="l9", text="주문 API를 만들었어요"),
            IntakeOp(op="moveLine", card="c1", line="l1", to="c9"),
        ],
        form(),
    )
    assert [line.text for line in added.slots.activities[0].lines] == ["주문 API를 만들었어요", "결제 API 개발"]
    off = apply_ops(slots(), [], [IntakeOp(op="addCard", activity=card)], form(activity=False))
    assert off.slots.activities == [] and off.ops == []


def test_index_puts_cards_lines_and_skills_in_place() -> None:
    applied = apply_ops(
        slots(),
        [],
        [
            IntakeOp(op="addCard", career={"id": "c9", "company": "가온랩"}, index=0),
            IntakeOp(op="addLine", card="c1", line="l9", text="정산 API 개발", index=0),
            IntakeOp(op="addSkill", card="c3", skill="Kafka", index=0),
            IntakeOp(op="addLine", card="c1", line="l8", text="맨 뒤 줄", index=99),
        ],
        form(),
    )
    assert [card.id for card in applied.slots.careers] == ["c9", "c1", "c2"]
    assert [line.id for line in applied.slots.careers[1].lines] == ["l9", "l1", "l8"]
    assert applied.slots.projects[0].skills == ["Kafka", "Java"]


def test_moved_line_goes_to_the_index() -> None:
    start = apply_ops(slots(), [], [IntakeOp(op="addLine", card="c3", line="l5", text="배치 개선")], form()).slots
    applied = apply_ops(start, [], [IntakeOp(op="moveLine", card="c1", line="l1", to="c3", index=0)], form())
    assert [line.id for line in applied.slots.projects[0].lines] == ["l1", "l5"]


def test_an_empty_answer_clears_it() -> None:
    answers = [IntakeAnswer(question_id="q1", text="원래 답")]
    clear = IntakeOp(op="setAnswer", question_id="q1", text="")
    applied = apply_ops(slots(), answers, [clear], form())
    assert applied.ops == [clear]
    assert applied.answers == []
    assert apply_ops(slots(), [], [clear], form()).ops == []
