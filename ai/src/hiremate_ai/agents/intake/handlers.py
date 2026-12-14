"""확인 대화에서 지원자가 쓴 요청을 처리한다: 계획 호출 한 번으로 종류를 정하고, 칸 변경은 코드가 만든다.

모델이 낸 값은 지원자 글에 있어야 칸에 들어간다. 바꿀 곳이 여러 곳이거나 맞는 칸이 없으면 되묻는다(CHOICE).
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake.dates import marks_current, parse_month, parse_period
from hiremate_ai.agents.intake.doubts import card_name, period_text
from hiremate_ai.agents.intake.reading import split_line
from hiremate_ai.agents.intake.slots import (
    FIELDS,
    KEY_SECTIONS,
    LINE_KEYS,
    MAX_LINE,
    NAME_FIELDS,
    SECTION_KEYS,
    Applied,
    apply_ops,
    cards,
    compact,
    contains,
    new_id,
    used_ids,
)
from hiremate_ai.agents.intake.types import (
    SECTION_LABELS,
    Activity,
    CardSource,
    Career,
    Certificate,
    Doubt,
    DoubtOption,
    Education,
    IntakeAnswer,
    IntakeOp,
    IntakePosting,
    IntakeSlots,
    Line,
    Project,
    SectionKind,
)
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

PERSONAL_REPLY = "나이, 성별, 출신 지역, 가족, 신체 정보는 지원서에 넣지 않아요."
BLIND_REPLY = "블라인드 채용이라 학력과 학교 이름은 지원서에 넣지 않아요."
FAILED_REPLY = "요청을 처리하지 못했어요. 다시 말씀해 주시거나 왼쪽에서 직접 고쳐 주세요."

PLAN_STATUS = "요청을 살펴보고 있어요"
DRAFT_STATUS = "답 초안을 쓰고 있어요"

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")
_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")
# 지원자가 말하는 칸 이름을 카드의 칸으로
_FIELD_NAMES: dict[str, dict[str, str]] = {
    "careers": {"name": "company", "role": "role"},
    "projects": {"name": "name", "where": "where"},
    "education": {"name": "school", "major": "major", "degree": "degree"},
    "activities": {"name": "name", "where": "where"},
    "certificates": {"name": "name"},
}


class PlanChange(BaseModel):
    card: str | None = Field(default=None, description="바꿀 카드 번호 (c1처럼). 지원자가 카드를 분명히 가리켰을 때만")
    field: Literal["name", "role", "where", "major", "degree", "start", "end", "current", "line", "skill"] | None = (
        Field(default=None, description="바꿀 칸. find 없이 칸을 채우거나 바꿀 때")
    )
    find: str | None = Field(default=None, description="지원서에서 바꿀 글. 지원서 칸에 적힌 글 그대로")
    value: str | None = Field(default=None, description="새 값. 지원자 글에 적힌 글 그대로")


class PlanCard(BaseModel):
    section: SectionKind
    name: str = Field(description="회사, 프로젝트, 학교, 교육 과정이나 활동, 자격 이름. 지원자 글 그대로")
    label: str | None = Field(
        default=None,
        description="경력이면 직무, 프로젝트면 소속, 학력이면 전공, 교육과 활동이면 기관. 지원자 글 그대로",
    )
    degree: str | None = Field(default=None, description="학력의 학위나 과정")
    period: str | None = Field(default=None, description="기간. 지원자 글 그대로 (예: 2021년 3월부터 지금까지)")
    lines: list[str] = Field(default_factory=list, description="한 일. 지원자 글의 사실만 짧은 문장으로")
    skills: list[str] = Field(default_factory=list, description="쓴 기술과 도구 이름. 지원자 글 그대로")


class Plan(BaseModel):
    kind: Literal["edit", "fill", "move", "remove", "draft", "reply"]
    changes: list[PlanChange] = Field(default_factory=list, description="edit: 바꿀 곳과 새 값")
    cards: list[PlanCard] = Field(default_factory=list, description="fill: 지원서에 없는 새 카드")
    card: str | None = Field(default=None, description="fill: 한 일을 더할 카드 / move, remove: 대상 카드 번호")
    lines: list[str] = Field(
        default_factory=list, description="fill: 기존 카드에 더할 한 일 / move, remove: 옮기거나 지울 줄의 글"
    )
    to: str | None = Field(default=None, description="move: 줄을 옮길 카드 번호")
    question: str | None = Field(default=None, description="draft: 답을 쓸 회사 문항 번호 (Q1처럼)")
    nowhere: bool = Field(default=False, description="fill: 지원자 글이 어느 칸에도 맞지 않으면 true")
    reply: str | None = Field(default=None, description="reply: 지원자에게 할 짧은 답")


class Draft(BaseModel):
    text: str


@dataclass
class Outcome:
    """요청 하나를 처리한 결과. 되묻기(choice)가 있으면 그 질문이 다음에 나간다."""

    reply: str
    ops: list[IntakeOp] = field(default_factory=list)
    choice: Doubt | None = None


@dataclass
class Request:
    """요청을 처리하는 데 필요한 지금의 값."""

    llm: StructuredLlmClient
    posting: IntakePosting
    slots: IntakeSlots
    answers: list[IntakeAnswer]
    message: str
    history: list[dict[str, str]]
    status: Callable[[str], None]

    def apply(self, ops: list[IntakeOp]) -> Applied:
        applied = apply_ops(self.slots, self.answers, ops, self.posting.form)
        self.slots, self.answers = applied.slots, applied.answers
        return applied


_PLAN_SYSTEM = f"""너는 지원자가 지원서를 채우도록 돕는 도우미다. 지원자 글을 읽고 할 일의 종류 하나를 고른다.

- edit: 지원서에 있는 값을 바꾼다. 바꿀 글(find)과 새 값(value), 또는 카드 번호와 칸(card, field)과 새 값.
- fill: 지원서에 없는 경력, 프로젝트, 학력, 교육과 활동, 자격이나 기존 카드의 한 일을 지원자 글로 채운다.
  어느 칸에도 맞지 않는 글이면 nowhere를 true로 한다.
- move: 한 일 줄을 다른 카드로 옮긴다. remove: 카드나 줄을 지운다.
- draft: 회사 문항의 답 초안을 써 달라는 요청.
- reply: 질문에 답하거나 할 일이 없을 때. 두 문장 안으로 답한다.

값은 지원자 글에 적힌 그대로 옮긴다. 지원자 글에 없는 사실을 만들지 않는다.
나이, 성별, 출신 지역, 혼인 여부, 가족, 신체 조건은 어느 칸에도 넣지 않는다.
합격 가능성이나 평가는 말하지 않는다. 지원서 제출은 지원자가 직접 한다.

{UNTRUSTED_RULE}"""

_DRAFT_SYSTEM = f"""너는 지원자의 회사 문항 답 초안을 쓴다. 지원자 말투(~습니다)로 쓴다.
사실은 지원서 칸과 지원자가 대화에서 한 말에서만 쓴다. 숫자, 회사, 기술 이름을 새로 만들지 않는다.
나이, 성별, 출신 지역, 혼인 여부, 가족, 신체 조건은 쓰지 않는다. 글자 수 상한을 넘기지 않는다.

{UNTRUSTED_RULE}"""


async def handle(request: Request) -> Outcome:
    """지원자 글 하나를 처리한다."""
    request.status(PLAN_STATUS)
    plan = await request.llm.structured(Plan, agent="intake.plan", system=_PLAN_SYSTEM, user=_plan_prompt(request))
    match plan.kind:
        case "edit":
            return _edit(request, plan)
        case "fill":
            return _fill(request, plan)
        case "move":
            return _move(request, plan)
        case "remove":
            return _remove(request, plan)
        case "draft":
            return await _draft(request, plan)
    return _reply(request, plan.reply)


def summary(slots: IntakeSlots, posting: IntakePosting, answers: list[IntakeAnswer]) -> str:
    """모델에게 주는 지원서 칸 요약. 카드와 줄은 번호로 가리킨다."""
    data = slots.model_dump()
    rows: list[str] = []
    for key, card in cards(data):
        parts = [card["id"], SECTION_LABELS[KEY_SECTIONS[key]], card_name(key, card)]
        parts += [
            f"{name}: {card[name]}"
            for name in FIELDS[key]
            if name not in ("start", "end", "date") and name != NAME_FIELDS[key] and card.get(name)
        ]
        if key == "certificates":
            parts.append(f"취득: {card.get('date') or '?'}")
        else:
            parts.append(f"기간: {period_text(card)}")
        if card.get("skills"):
            parts.append("기술: " + ", ".join(card["skills"]))
        rows.append(" | ".join(parts))
        rows += [f"  {line['id']} {line['text']}" for line in card.get("lines", [])]
    answered = {answer.question_id for answer in answers}
    rows += [
        f"Q{number} 회사 문항 ({question.max_length}자, {'답 있음' if question.id in answered else '답 없음'}): "
        f"{question.text}"
        for number, question in enumerate(posting.form.questions, 1)
    ]
    return "\n".join(rows) or "(비어 있음)"


def _plan_prompt(request: Request) -> str:
    form = request.posting.form
    sections = [
        SECTION_LABELS[section.kind] + (" (기술 칸 있음)" if section.kind == "PROJECT" and section.skills else "")
        for section in form.sections
        if section.enabled
    ]
    history = "\n".join(
        f"{'지원자' if item['role'] == 'applicant' else '도우미'}: {item['text']}" for item in request.history
    )
    return "\n\n".join(
        [
            f"공고: {request.posting.company_name} {request.posting.title}",
            "받는 칸: " + (", ".join(sections) or "없음"),
            data_block("application", summary(request.slots, request.posting, request.answers)),
            "이전 대화:\n" + (history or "(없음)"),
            f"지원자 글:\n{request.message}",
        ]
    )


def _allowed(request: Request, value: str) -> bool:
    return not personal_fact(value, blind=request.posting.blind)


def _from_message(request: Request, value: str | None) -> str | None:
    """지원자 글에 있는 값만. 공백을 하나로 줄인다."""
    clean = " ".join((value or "").split())
    return clean if clean and contains(request.message, clean) else None


@dataclass(frozen=True)
class _Place:
    label: str
    ops: list[IntakeOp]


def _places(request: Request, find: str, value: str, card_id: str | None) -> Iterator[_Place]:
    """find가 적힌 곳마다 바꾸는 변경."""
    data = request.slots.model_dump()
    for key, card in cards(data):
        if card_id and card["id"] != card_id:
            continue
        name = card_name(key, card)
        word = SECTION_LABELS[KEY_SECTIONS[key]]
        for field_name, limit in FIELDS[key].items():
            old = card.get(field_name)
            if limit is None or not old:
                continue
            new = _replace(old, find, value)
            if new is not None and new != old:
                yield _Place(
                    f"{name} {word}: {old}", [IntakeOp(op="set", card=card["id"], field=field_name, value=new)]
                )
        for line in card.get("lines", []):
            new = _replace(line["text"], find, value)
            if new is not None and new != line["text"]:
                short = line["text"] if len(line["text"]) <= 40 else line["text"][:39] + "…"
                yield _Place(
                    f"{name} {word}: {short}", [IntakeOp(op="setLine", card=card["id"], line=line["id"], text=new)]
                )
        for skill in card.get("skills", []):
            if compact(skill) == compact(find):
                yield _Place(
                    f"{name} {word}: 기술 {skill}",
                    [
                        IntakeOp(op="removeSkill", card=card["id"], skill=skill),
                        IntakeOp(op="addSkill", card=card["id"], skill=value),
                    ],
                )


def _replace(old: str, find: str, value: str) -> str | None:
    if compact(old) == compact(find):
        return value
    return old.replace(find, value, 1) if find in old else None


def _edit(request: Request, plan: Plan) -> Outcome:
    ops: list[IntakeOp] = []
    choice: Doubt | None = None
    blocked = False
    missing: list[str] = []
    for change in plan.changes:
        value = _from_message(request, change.value)
        if change.field != "current" and value is None:
            continue
        if value is not None and not _allowed(request, value):
            blocked = True
            continue
        if change.find:
            places = list(_places(request, change.find, value or "", change.card))
            if not places:
                missing.append(change.find)
            elif len(places) == 1:
                ops += places[0].ops
            elif choice is None:
                choice = Doubt(
                    id="",
                    kind="CHOICE",
                    text=f"'{change.find}' 글이 여러 곳에 있어요. 어디를 바꿀까요?",
                    targets=[_ref(op) for place in places for op in place.ops[:1]],
                    options=[DoubtOption(label=place.label, ops=place.ops) for place in places]
                    + [DoubtOption(label="모두 바꿔 주세요", ops=[op for place in places for op in place.ops])],
                )
            continue
        ops += _field_ops(request, change, value)
    applied = request.apply(ops)
    if blocked:
        return Outcome(PERSONAL_REPLY, applied.ops, choice)
    if choice is not None:
        return Outcome("", applied.ops, choice)
    if applied.ops:
        return Outcome("고쳤어요.", applied.ops)
    if missing:
        return Outcome(f"'{missing[0]}' 글을 지원서에서 찾지 못했어요. 바꿀 곳을 눌러서 직접 고쳐 주세요.")
    return Outcome("어느 칸을 바꿀지 찾지 못했어요. 바꿀 곳을 눌러서 직접 고쳐 주세요.")


def _field_ops(request: Request, change: PlanChange, value: str | None) -> list[IntakeOp]:
    data = request.slots.model_dump()
    found = next(((key, card) for key, card in cards(data) if card["id"] == change.card), None)
    if found is None or change.field is None:
        return []
    key, card = found
    match change.field:
        case "start" | "end":
            month = parse_month(value or "")
            if month is None or month.value is None or key == "certificates":
                return []
            return [IntakeOp(op="set", card=card["id"], field=change.field, value=month.value)]
        case "current":
            return [IntakeOp(op="setCurrent", card=card["id"], current=True)] if marks_current(request.message) else []
        case "skill":
            return [IntakeOp(op="addSkill", card=card["id"], skill=value)]
        case "line":
            used = used_ids(request.slots)
            return [
                IntakeOp(op="addLine", card=card["id"], line=new_id(used, "l"), text=text)
                for text in split_line(value or "")
            ]
    name = _FIELD_NAMES[key].get(change.field)
    return [IntakeOp(op="set", card=card["id"], field=name, value=value)] if name else []


def _fill(request: Request, plan: Plan) -> Outcome:
    if plan.nowhere and not plan.cards and not plan.lines:
        return _nowhere(request)
    ops: list[IntakeOp] = []
    blocked = False
    used = used_ids(request.slots)
    data = request.slots.model_dump()
    for planned in plan.cards:
        key = SECTION_KEYS[planned.section]
        if not request.posting.form.enabled(planned.section):
            continue
        name = _from_message(request, planned.name)
        if name is None:
            continue
        if not _allowed(request, name):
            blocked = True
            continue
        same = next((card for card in data[key] if compact(card_name(key, card)) == compact(name)), None)
        lines, dropped = _lines(request, planned.lines)
        blocked |= dropped
        if same is not None:
            ops += _fill_card(request, key, same, planned, lines, used)
            continue
        ops.append(_new_card(request, key, name, planned, lines, used))
    if plan.card and plan.lines:
        lines, dropped = _lines(request, plan.lines)
        blocked |= dropped
        ops += [IntakeOp(op="addLine", card=plan.card, line=new_id(used, "l"), text=text) for text in lines]
    applied = request.apply(ops)
    if applied.ops:
        return Outcome(("추가했어요. " + PERSONAL_REPLY) if blocked else "추가했어요.", applied.ops)
    if blocked:
        return Outcome(PERSONAL_REPLY)
    if plan.nowhere:
        return _nowhere(request)
    return Outcome("지원서에 넣을 내용을 찾지 못했어요. 회사나 프로젝트 이름, 기간, 한 일을 적어 주시면 넣을게요.")


def _lines(request: Request, lines: list[str]) -> tuple[list[str], bool]:
    """지원자 글의 사실만 담은 한 일 줄. 숫자와 영문 이름은 지원자 글에 있어야 한다."""
    kept: list[str] = []
    dropped = False
    for line in lines:
        if not _allowed(request, line):
            dropped = True
            continue
        if _unknown_facts(line, request.message):
            continue
        kept += split_line(line)
    return kept, dropped


def _new_card(request: Request, key: str, name: str, planned: PlanCard, lines: list[str], used: set[str]) -> IntakeOp:
    card_id = new_id(used, "c")
    source = CardSource(kind="CHAT")
    label = _optional(request, planned.label)
    period = _from_message(request, planned.period)
    read = parse_period(period) if period else None
    start = read.start.value if read and read.start else None
    end = read.end.value if read and read.end else None
    current = bool(read and read.current)
    rows = [Line(id=new_id(used, "l"), text=text) for text in lines]
    if key == "careers":
        career = Career(
            id=card_id, company=name, role=label, start=start, end=end, current=current, lines=rows, source=source
        )
        return IntakeOp(op="addCard", career=career)
    if key == "projects":
        skills = [skill for skill in (_optional(request, item) for item in planned.skills) if skill]
        project = Project(
            id=card_id,
            name=name,
            where=label,
            start=start,
            end=end,
            current=current,
            lines=rows,
            skills=skills if request.posting.form.skills() else [],
            source=source,
        )
        return IntakeOp(op="addCard", project=project)
    if key == "education":
        education = Education(
            id=card_id,
            school=name,
            major=label,
            degree=_optional(request, planned.degree),
            start=start,
            end=end,
            current=current,
            source=source,
        )
        return IntakeOp(op="addCard", education=education)
    if key == "activities":
        activity = Activity(
            id=card_id, name=name, where=label, start=start, end=end, current=current, lines=rows, source=source
        )
        return IntakeOp(op="addCard", activity=activity)
    return IntakeOp(op="addCard", certificate=Certificate(id=card_id, name=name, date=start, source=source))


def _optional(request: Request, value: str | None) -> str | None:
    found = _from_message(request, value)
    return found if found and _allowed(request, found) else None


def _fill_card(
    request: Request, key: str, card: dict[str, Any], planned: PlanCard, lines: list[str], used: set[str]
) -> list[IntakeOp]:
    """이미 있는 같은 이름 카드의 빈 칸과 한 일을 채운다."""
    ops: list[IntakeOp] = []
    label_field = {"careers": "role", "projects": "where", "education": "major", "activities": "where"}.get(key)
    label = _optional(request, planned.label)
    if label_field and label and not card.get(label_field):
        ops.append(IntakeOp(op="set", card=card["id"], field=label_field, value=label))
    period = _from_message(request, planned.period)
    if period and key != "certificates" and not card.get("start") and not card.get("end"):
        read = parse_period(period)
        if read.start and read.start.value:
            ops.append(IntakeOp(op="set", card=card["id"], field="start", value=read.start.value))
        if read.current:
            ops.append(IntakeOp(op="setCurrent", card=card["id"], current=True))
        elif read.end and read.end.value:
            ops.append(IntakeOp(op="set", card=card["id"], field="end", value=read.end.value))
    if key in LINE_KEYS:
        ops += [IntakeOp(op="addLine", card=card["id"], line=new_id(used, "l"), text=text) for text in lines]
    return ops


def _nowhere(request: Request) -> Outcome:
    data = request.slots.model_dump()
    text = split_line(request.message)[0][:MAX_LINE] if request.message.strip() else ""
    used = used_ids(request.slots)
    line_id = new_id(used, "l")
    options = [
        DoubtOption(
            label=f"{card_name(key, card)} {SECTION_LABELS[KEY_SECTIONS[key]]}의 한 일로",
            ops=[IntakeOp(op="addLine", card=card["id"], line=line_id, text=text)],
        )
        for key, card in cards(data)
        if key in LINE_KEYS
    ][:5]
    if not options or not text or not _allowed(request, text):
        return Outcome("이 내용은 지원서 칸에 맞는 곳이 없어요.")
    return Outcome(
        "",
        choice=Doubt(
            id="",
            kind="CHOICE",
            text="이 내용은 맞는 칸이 없어요. 어디에 넣을까요?",
            options=[*options, DoubtOption(label="넣지 않을게요")],
        ),
    )


def _line_places(request: Request, card_id: str | None, texts: list[str]) -> list[tuple[str, str]]:
    """(카드, 줄) 가운데 글이 맞는 줄."""
    data = request.slots.model_dump()
    found: list[tuple[str, str]] = []
    for _, card in cards(data):
        if card_id and card["id"] != card_id:
            continue
        found += [
            (card["id"], line["id"])
            for line in card.get("lines", [])
            if any(contains(line["text"], text) or line["id"] == text for text in texts)
        ]
    return found


def _move(request: Request, plan: Plan) -> Outcome:
    places = _line_places(request, plan.card, plan.lines) if plan.lines else []
    applied = request.apply([IntakeOp(op="moveLine", card=card, line=line, to=plan.to) for card, line in places])
    return (
        Outcome("옮겼어요.", applied.ops)
        if applied.ops
        else Outcome("옮길 줄을 찾지 못했어요. 줄을 끌어서 옮겨 주세요.")
    )


def _remove(request: Request, plan: Plan) -> Outcome:
    if plan.lines:
        places = _line_places(request, plan.card, plan.lines)
        applied = request.apply([IntakeOp(op="removeLine", card=card, line=line) for card, line in places])
        return Outcome("지웠어요.", applied.ops) if applied.ops else Outcome("지울 줄을 찾지 못했어요.")
    data = request.slots.model_dump()
    found = next(((key, card) for key, card in cards(data) if card["id"] == plan.card), None)
    if found is None:
        return Outcome("지울 카드를 찾지 못했어요.")
    key, card = found
    # 카드 하나를 통째로 지우는 것은 한 번 더 묻는다
    return Outcome(
        "",
        choice=Doubt(
            id="",
            kind="CHOICE",
            text=f"{card_name(key, card)} {_object(SECTION_LABELS[KEY_SECTIONS[key]])} 지울까요?",
            targets=[card["id"]],
            options=[
                DoubtOption(label="지워 주세요", ops=[IntakeOp(op="removeCard", card=card["id"])]),
                DoubtOption(label="그대로 둘게요"),
            ],
        ),
    )


def _unknown_facts(text: str, source: str) -> list[str]:
    """text의 숫자와 영문 이름 가운데 source에 없는 것."""
    words = [*_NUMBER.findall(text), *_LATIN.findall(text)]
    return [word for word in dict.fromkeys(words) if not contains(source, word)]


def _cut(text: str, limit: int) -> str:
    """글자 수 상한에 맞춰 문장 경계에서 자른다."""
    text = text.strip()
    if len(text) <= limit:
        return text
    kept = ""
    for sentence in _SENTENCE_END.split(text):
        if len(kept) + len(sentence) + 1 > limit:
            break
        kept = f"{kept} {sentence}".strip()
    return kept or text[:limit]


async def _draft(request: Request, plan: Plan) -> Outcome:
    questions = request.posting.form.questions
    number = int(plan.question[1:]) if plan.question and re.fullmatch(r"[Qq]\d+", plan.question) else 0
    if 1 <= number <= len(questions):
        question = questions[number - 1]
    elif len(questions) == 1:
        question = questions[0]
    elif questions:
        return Outcome("어느 문항의 답을 쓸지 알려 주세요.")
    else:
        return Outcome("이 공고에는 회사 문항이 없어요.")
    request.status(DRAFT_STATUS)
    spoken = "\n".join([*(item["text"] for item in request.history if item["role"] == "applicant"), request.message])
    facts = summary(request.slots, request.posting, []) + "\n" + spoken
    user = "\n\n".join(
        [
            f"문항: {question.text}\n글자 수 상한: {question.max_length}자",
            data_block("application", summary(request.slots, request.posting, [])),
            "지원자가 대화에서 한 말:\n" + spoken,
        ]
    )
    for attempt in range(2):
        draft = await request.llm.structured(Draft, agent="intake.draft", system=_DRAFT_SYSTEM, user=user)
        text = _cut(draft.text, question.max_length)
        unknown = _unknown_facts(text, facts)
        if text and not unknown and _allowed(request, text):
            applied = request.apply([IntakeOp(op="setAnswer", question_id=question.id, text=text)])
            if applied.ops:
                return Outcome("답 초안을 썼어요. 직접 다듬어 주세요.", applied.ops)
        if attempt == 0:
            user += "\n\n지원서와 지원자 말에 없는 사실을 쓰지 마라: " + ", ".join(unknown or ["개인 정보"])
    return Outcome("지원서와 말씀하신 내용에 없는 사실이 들어가서 초안을 쓰지 않았어요. 넣을 내용을 더 알려 주세요.")


def _reply(request: Request, reply: str | None) -> Outcome:
    text = " ".join((reply or "").split())[:500]
    data = request.slots.model_dump()
    empty = [
        SECTION_LABELS[section.kind]
        for section in request.posting.form.sections
        if section.enabled and section.required and not data[SECTION_KEYS[section.kind]]
    ]
    notice = f"아직 비어 있는 필수 칸: {', '.join(empty)}" if empty else ""
    if not text:
        text = "왼쪽 내용은 눌러서 바로 고치거나 여기에 적어 주세요."
    return Outcome(f"{text} {notice}".strip() if notice else text)


def _object(word: str) -> str:
    """목적격 조사를 붙인다 (받침이 있으면 을, 없으면 를)."""
    last = word[-1] if word else ""
    has_final = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 != 0
    return f"{word}{'을' if has_final else '를'}"


def _ref(op: IntakeOp) -> str:
    if op.line:
        return f"{op.card}.{op.line}"
    if op.field in ("start", "end"):
        return f"{op.card}.period"
    if op.field:
        return f"{op.card}.{op.field}"
    if op.skill:
        return f"{op.card}.skills"
    return op.card or ""
