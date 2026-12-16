"""턴 하나 동안의 칸 사본과 되돌리기.

칸 사본(Sheet)은 화면이 보낸 칸 값에 이번 턴의 변경을 적용해 둔다. 변경마다 되돌리는 변경과 바꾼 뒤의 값을 기록한다.
되돌리기는 칸을 바꾼 턴을 하나씩 거꾸로 되돌린다. 바꾼 뒤 지원자가 직접 고친 곳은 그대로 둔다.
되돌릴 목록은 ai 서버 메모리의 대화 세션에만 둔다.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from hiremate_ai.agents.intake.slots import apply_ops, cards
from hiremate_ai.agents.intake.types import (
    Activity,
    Award,
    Career,
    Certificate,
    Education,
    FormSpec,
    IntakeAnswer,
    IntakeOp,
    IntakeSlots,
    Language,
    Project,
)

MAX_UNDO = 10
"""되돌릴 수 있는 최근 턴 수."""

_PERIOD = ("start", "end", "current")
_CARD_OPS: dict[str, Callable[[dict[str, Any]], IntakeOp]] = {
    "careers": lambda card: IntakeOp(op="addCard", career=Career.model_validate(card)),
    "projects": lambda card: IntakeOp(op="addCard", project=Project.model_validate(card)),
    "education": lambda card: IntakeOp(op="addCard", education=Education.model_validate(card)),
    "activities": lambda card: IntakeOp(op="addCard", activity=Activity.model_validate(card)),
    "awards": lambda card: IntakeOp(op="addCard", award=Award.model_validate(card)),
    "certificates": lambda card: IntakeOp(op="addCard", certificate=Certificate.model_validate(card)),
    "languages": lambda card: IntakeOp(op="addCard", language=Language.model_validate(card)),
}


class Step(BaseModel):
    """변경 하나를 되돌리는 법. place의 지금 값이 after와 같을 때만 inverse를 적용한다."""

    place: list[str]
    after: Any
    inverse: list[IntakeOp]


@dataclass
class Sheet:
    """턴 하나 동안의 칸 사본. ops는 화면에 보낼 변경, steps는 이번 턴에 바꾼 것을 되돌리는 법이다."""

    form: FormSpec
    slots: IntakeSlots
    answers: list[IntakeAnswer]
    ops: list[IntakeOp] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)

    def apply(self, ops: list[IntakeOp], *, undoable: bool = True) -> list[IntakeOp]:
        """적용할 수 있는 변경만 차례로 적용하고 적용한 변경을 돌려준다. undoable이면 되돌리는 법을 남긴다."""
        applied: list[IntakeOp] = []
        for op in ops:
            before = _State.of(self.slots, self.answers)
            result = apply_ops(self.slots, self.answers, [op], self.form)
            if not result.ops:
                continue
            self.slots, self.answers = result.slots, result.answers
            applied.append(op)
            if undoable:
                self.steps.append(_step(before, op, _State.of(self.slots, self.answers)))
        self.ops += applied
        return applied


@dataclass(frozen=True)
class Undone:
    turns: int
    """되돌린 턴 수."""
    kept: int
    """그사이 바뀌어 그대로 둔 변경 수."""


def undo(sheet: Sheet, changes: list[list[Step]], count: int) -> Undone:
    """최근 count턴의 변경을 거꾸로 되돌리고 changes에서 뺀다. 되돌린 변경은 다시 되돌릴 목록에 넣지 않는다."""
    turns = 0
    kept = 0
    while changes and turns < max(count, 0):
        steps = changes.pop()
        turns += 1
        for step in reversed(steps):
            now = _State.of(sheet.slots, sheet.answers)
            if now.look(step.place) != step.after or not sheet.apply(step.inverse, undoable=False):
                kept += 1
    return Undone(turns, kept)


def remember(changes: list[list[Step]], steps: list[Step]) -> list[list[Step]]:
    """이번 턴의 변경을 되돌릴 목록 끝에 더한다. 최근 MAX_UNDO턴만 둔다."""
    return [*changes, steps][-MAX_UNDO:] if steps else changes


@dataclass(frozen=True)
class _State:
    data: dict[str, Any]
    texts: dict[str, str]

    @classmethod
    def of(cls, slots: IntakeSlots, answers: list[IntakeAnswer]) -> "_State":
        return cls(slots.model_dump(mode="json"), {answer.question_id: answer.text for answer in answers})

    def card(self, card_id: str | None) -> tuple[str, int, dict[str, Any]] | None:
        for key, card in cards(self.data):
            if card["id"] == card_id:
                return key, self.data[key].index(card), card
        return None

    def line(self, line_id: str | None) -> tuple[str, int, dict[str, Any]] | None:
        """(카드, 자리, 줄)."""
        for _, card in cards(self.data):
            for index, line in enumerate(card.get("lines", [])):
                if line["id"] == line_id:
                    return card["id"], index, line
        return None

    def look(self, place: list[str]) -> Any:
        """place의 지금 값. 카드나 줄이 없으면 None이다."""
        kind, target, *rest = place
        if kind == "answer":
            return self.texts.get(target)
        if kind == "line":
            found = self.line(target)
            return [found[0], found[2]["text"]] if found else None
        card = self.card(target)
        if card is None:
            return None
        values = card[2]
        match kind:
            case "card":
                return values
            case "period":
                return [values.get(name) for name in _PERIOD]
            case "skill":
                return any(skill.casefold() == rest[0].casefold() for skill in values.get("skills", []))
        return [values.get(rest[0])]


def _step(before: _State, op: IntakeOp, after: _State) -> Step:
    """적용한 변경 op를 되돌리는 법."""
    match op.op:
        case "setAnswer":
            question = op.question_id or ""
            return Step(
                place=["answer", question],
                after=after.look(["answer", question]),
                inverse=[IntakeOp(op="setAnswer", question_id=question, text=before.texts.get(question, ""))],
            )
        case "addCard":
            card_id = next(
                model.id
                for model in (op.career, op.project, op.education, op.activity, op.award, op.certificate, op.language)
                if model
            )
            return Step(place=["card", card_id], after=after.look(["card", card_id]), inverse=[_remove(card_id)])
        case "setLine" | "addLine" | "removeLine" | "moveLine":
            return _line_step(before, op, after)
        case "addSkill" | "removeSkill":
            return _skill_step(before, op, after)
    found = before.card(op.card)
    assert found is not None, "적용한 변경의 카드가 없다"
    key, index, card = found
    if op.op == "removeCard":
        return Step(
            place=["card", card["id"]], after=None, inverse=[_CARD_OPS[key](card).model_copy(update={"index": index})]
        )
    if op.op == "setCurrent" or op.field in _PERIOD:
        place = ["period", card["id"]]
        return Step(place=place, after=after.look(place), inverse=_period_ops(card))
    place = ["field", card["id"], op.field or ""]
    return Step(
        place=place,
        after=after.look(place),
        inverse=[IntakeOp(op="set", card=card["id"], field=op.field, value=card.get(op.field or ""))],
    )


def _remove(card_id: str) -> IntakeOp:
    return IntakeOp(op="removeCard", card=card_id)


def _period_ops(card: dict[str, Any]) -> list[IntakeOp]:
    """카드 기간을 card의 값으로 돌리는 변경. 끝부터 비워 시작과 끝의 순서 검사에 걸리지 않게 한다."""
    card_id = card["id"]
    ops = [
        IntakeOp(op="setCurrent", card=card_id, current=False),
        IntakeOp(op="set", card=card_id, field="end", value=None),
        IntakeOp(op="set", card=card_id, field="start", value=card.get("start")),
    ]
    if card.get("current"):
        ops.append(IntakeOp(op="setCurrent", card=card_id, current=True))
    elif card.get("end"):
        ops.append(IntakeOp(op="set", card=card_id, field="end", value=card["end"]))
    return ops


def _line_step(before: _State, op: IntakeOp, after: _State) -> Step:
    line_id = op.line or ""
    place = ["line", line_id]
    found = before.line(line_id)
    if op.op == "addLine" or found is None:
        return Step(
            place=place, after=after.look(place), inverse=[IntakeOp(op="removeLine", card=op.card, line=line_id)]
        )
    card_id, index, line = found
    match op.op:
        case "setLine":
            inverse = IntakeOp(op="setLine", card=card_id, line=line_id, text=line["text"])
        case "removeLine":
            inverse = IntakeOp(op="addLine", card=card_id, line=line_id, text=line["text"], index=index)
        case _:
            inverse = IntakeOp(op="moveLine", card=op.to, line=line_id, to=card_id, index=index)
    return Step(place=place, after=after.look(place), inverse=[inverse])


def _skill_step(before: _State, op: IntakeOp, after: _State) -> Step:
    skill = (op.skill or "").strip()
    place = ["skill", op.card or "", skill]
    if op.op == "addSkill":
        return Step(place=place, after=True, inverse=[IntakeOp(op="removeSkill", card=op.card, skill=skill)])
    found = before.card(op.card)
    skills: list[str] = found[2].get("skills", []) if found else []
    index = next((number for number, value in enumerate(skills) if value.casefold() == skill.casefold()), None)
    original = skills[index] if index is not None else skill
    return Step(
        place=place,
        after=after.look(place),
        inverse=[IntakeOp(op="addSkill", card=op.card, skill=original, index=index)],
    )
