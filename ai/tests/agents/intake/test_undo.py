from hiremate_ai.agents.intake.slots import apply_ops
from hiremate_ai.agents.intake.types import (
    CompanyQuestion,
    FormSection,
    FormSpec,
    IntakeAnswer,
    IntakeOp,
    IntakeSlots,
)
from hiremate_ai.agents.intake.undo import MAX_UNDO, Sheet, Step, remember, undo

FORM = FormSpec(
    sections=[
        FormSection(kind="CAREER", enabled=True, required=False, skills=False),
        FormSection(kind="PROJECT", enabled=True, required=False, skills=True),
    ],
    files="OPTIONAL",
    questions=[CompanyQuestion(id="q1", text="지원 동기", max_length=100)],
)


def slots() -> IntakeSlots:
    return IntakeSlots.model_validate(
        {
            "careers": [
                {
                    "id": "c1",
                    "company": "한빛카드",
                    "role": "백엔드 개발자",
                    "start": "2022.03",
                    "end": "2024.02",
                    "lines": [{"id": "l1", "text": "결제 API 개발"}, {"id": "l2", "text": "정산 배치 개선"}],
                },
                {"id": "c2", "company": "다온커머스", "start": "2019.01", "end": "2022.02"},
            ],
            "projects": [{"id": "c3", "name": "정산 배치 개선", "skills": ["Java", "Kafka"]}],
        }
    )


def changed(*ops: IntakeOp, answers: list[IntakeAnswer] | None = None) -> tuple[Sheet, list[list[Step]]]:
    sheet = Sheet(FORM, slots(), answers or [])
    assert sheet.apply(list(ops)) == list(ops)
    return sheet, [sheet.steps]


def screen(sheet: Sheet, answers: list[IntakeAnswer] | None = None) -> IntakeSlots:
    """화면이 받은 변경을 처음 칸 값에 적용한 결과. ai의 칸 사본과 같아야 한다."""
    applied = apply_ops(slots(), answers or [], sheet.ops, FORM)
    assert applied.ops == sheet.ops
    return applied.slots


def test_undo_restores_a_field_and_the_screen_gets_the_same_ops() -> None:
    sheet, changes = changed(IntakeOp(op="set", card="c1", field="role", value="서버 개발자"))

    done = undo(sheet, changes, 1)

    assert (done.turns, done.kept) == (1, 0)
    assert sheet.slots == slots()
    assert screen(sheet) == slots()
    assert changes == []


def test_a_removed_card_and_line_come_back_in_place() -> None:
    sheet, changes = changed(IntakeOp(op="removeLine", card="c1", line="l1"), IntakeOp(op="removeCard", card="c1"))

    undo(sheet, changes, 1)

    assert sheet.slots == slots()
    assert screen(sheet) == slots()


def test_moved_line_and_period_go_back() -> None:
    sheet, changes = changed(
        IntakeOp(op="moveLine", card="c1", line="l1", to="c3"),
        IntakeOp(op="setCurrent", card="c1", current=True),
        IntakeOp(op="set", card="c2", field="start", value="2018.05"),
        IntakeOp(op="removeSkill", card="c3", skill="java"),
        IntakeOp(op="addSkill", card="c3", skill="Redis"),
    )

    undo(sheet, changes, 1)

    assert sheet.slots == slots()
    assert screen(sheet) == slots()


def test_places_the_applicant_changed_afterwards_are_kept() -> None:
    sheet, changes = changed(
        IntakeOp(op="set", card="c1", field="role", value="서버 개발자"),
        IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 고쳤습니다"),
    )
    # 다음 턴: 화면에서 지원자가 직무를 직접 고쳤다
    later = Sheet(
        FORM,
        apply_ops(sheet.slots, [], [IntakeOp(op="set", card="c1", field="role", value="플랫폼 개발자")], FORM).slots,
        [],
    )

    done = undo(later, changes, 1)

    assert (done.turns, done.kept) == (1, 1)
    assert later.slots.careers[0].role == "플랫폼 개발자"
    assert later.slots.careers[0].lines[1].text == "정산 배치 개선"


def test_undoing_a_first_draft_clears_the_answer() -> None:
    sheet, changes = changed(IntakeOp(op="setAnswer", question_id="q1", text="결제를 좋아합니다"))

    undo(sheet, changes, 1)

    assert sheet.answers == []
    assert sheet.ops[-1] == IntakeOp(op="setAnswer", question_id="q1", text="")


def test_undo_goes_back_turn_by_turn_and_is_not_itself_undoable() -> None:
    sheet = Sheet(FORM, slots(), [])
    changes: list[list[Step]] = []
    for role in ("서버 개발자", "플랫폼 개발자", "결제 개발자"):
        turn = Sheet(FORM, sheet.slots, [])
        turn.apply([IntakeOp(op="set", card="c1", field="role", value=role)])
        changes = remember(changes, turn.steps)
        sheet = turn

    back = Sheet(FORM, sheet.slots, [])
    assert undo(back, changes, 2).turns == 2
    assert back.slots.careers[0].role == "서버 개발자"
    assert back.steps == []
    assert len(changes) == 1
    assert undo(back, changes, 5).turns == 1
    assert back.slots.careers[0].role == "백엔드 개발자"
    assert undo(back, changes, 1).turns == 0


def test_only_recent_changes_are_kept() -> None:
    changes: list[list[Step]] = []
    for number in range(MAX_UNDO + 3):
        turn = Sheet(FORM, slots(), [])
        turn.apply([IntakeOp(op="set", card="c1", field="role", value=f"개발자 {number}")])
        changes = remember(changes, turn.steps)

    assert len(changes) == MAX_UNDO
    assert remember(changes, []) == changes
