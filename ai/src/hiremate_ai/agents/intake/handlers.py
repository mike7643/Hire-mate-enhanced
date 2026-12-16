"""확인 대화의 도구가 부르는 처리기. 칸 변경은 코드가 만들어 턴의 칸 사본(Sheet)에 쌓는다.

칸에는 지원자 글에 적힌 값만 넣는다. 바꿀 곳이 여러 곳이면 어디인지 고르게 하고(CHOICE), 카드를 통째로 지우는 것은
한 번 더 묻는다. 처리기는 모델에게 돌려줄 짧은 결과 글을 내고, 지원자에게 할 말(notes)과 질문은 Work에 쌓는다.
되묻기(CLARIFY)의 질문과 버튼 글은 코드가 쓴다.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake.dates import marks_current, months, parse_month, parse_period
from hiremate_ai.agents.intake.doubts import card_name, period_text
from hiremate_ai.agents.intake.edits import CARD_WORDS, replace, texts
from hiremate_ai.agents.intake.files import locate
from hiremate_ai.agents.intake.reading import split_line
from hiremate_ai.agents.intake.slots import (
    DATE_KEYS,
    FIELDS,
    KEY_SECTIONS,
    LINE_KEYS,
    MAX_LINE,
    NAME_FIELDS,
    SECTION_KEYS,
    cards,
    compact,
    contains,
    exam_line,
    exam_name,
    new_id,
    used_ids,
)
from hiremate_ai.agents.intake.types import (
    SECTION_LABELS,
    Activity,
    Award,
    CardSource,
    Career,
    Certificate,
    Edit,
    Education,
    FileText,
    IntakeAnswer,
    IntakeOp,
    IntakePosting,
    IntakeSlots,
    Language,
    Line,
    Option,
    Project,
    Quote,
    SectionKind,
    Waiting,
)
from hiremate_ai.agents.intake.undo import Sheet, Step
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

PERSONAL_REPLY = "나이, 성별, 출신 지역, 가족, 신체 정보는 지원서에 넣지 않아요."
BLIND_REPLY = "블라인드 채용이라 학력과 학교 이름은 지원서에 넣지 않아요."
FAILED_REPLY = "요청을 처리하지 못했어요. 다시 말씀해 주시거나 왼쪽에서 직접 고쳐 주세요."
GIVE_UP_REPLY = "여러 번 여쭤봐도 알아듣지 못했어요. 바꿀 곳을 눌러서 왼쪽에서 직접 고쳐 주세요."
CHANGED_REPLY = "고쳤어요."
ADDED_REPLY = "추가했어요."
DRAFT_STATUS = "답 초안을 쓰고 있어요"

MAX_ASKS = 2
"""같은 부탁에 되묻는 수."""
MAX_BUTTONS = 6

ChangeField = Literal["name", "role", "where", "major", "degree", "score", "start", "end", "current", "skill", "line"]
_CHANGE_WORDS: dict[str, str] = {
    "name": "이름",
    "role": "직무",
    "where": "소속",
    "major": "전공",
    "degree": "학위",
    "score": "점수나 등급",
    "start": "시작",
    "end": "끝",
    "current": "진행 중 표시",
    "skill": "기술",
    "line": "한 일",
}
Missing = Literal["target", "value", "period", "problem"]

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")
_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")
# 지원자가 말하는 칸 이름을 카드의 칸으로
_FIELD_NAMES: dict[str, dict[str, str]] = {
    "careers": {"name": "company", "role": "role"},
    "projects": {"name": "name", "where": "where"},
    "education": {"name": "school", "major": "major", "degree": "degree"},
    "activities": {"name": "name", "where": "where"},
    "awards": {"name": "name", "where": "where"},
    "certificates": {"name": "name"},
    "languages": {"name": "name", "score": "score"},
}
ASKS: dict[str, str] = {
    "value": "어떤 값으로 바꿀까요? 넣을 글을 그대로 적어 주세요.",
    "period": "기간을 2023.05 ~ 2024.02처럼 적어 주세요.",
    "problem": "어떤 걸 도와드릴까요? '오타 확인해 줘'나 '직무를 서버 개발자로 바꿔 줘'처럼 말해 주세요.",
}


class Draft(BaseModel):
    text: str


@dataclass
class Work:
    """지원자 부탁 하나를 처리하는 동안의 값. 도구가 runtime.context로 읽는다. 저장하지 않는다.

    모델 연결은 넣지 않는다. 모델을 부르는 도구는 assistant가 모델 연결을 담아 만든다.

    sheet는 턴의 칸 사본이고 changes는 되돌릴 목록이다. message는 지원자 글(되물은 답을 합친 글), hints는 되묻기에서
    버튼으로 고른 대상이다. 버튼 글은 코드가 쓴 글이라 칸에 넣을 값의 근거로 쓰지 않는다.
    """

    posting: IntakePosting
    sheet: Sheet
    message: str
    status: Callable[[str], None]
    hints: list[str] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    changes: list[list[Step]] = field(default_factory=list)
    texts: list[FileText] = field(default_factory=list)
    """읽어 둔 파일의 쪽별 글. 턴마다 요청으로 받고 저장하지 않는다."""
    tries: int = 0
    asked_place: bool = False
    """파일에서 찾은 글을 어디에 넣을지 묻는 질문을 쌓았다."""
    found_files: bool = False
    """이번 부탁에서 파일 글을 찾았다."""
    not_found: str = ""
    """파일에서 찾지 못했다는 말. 다른 찾기로 찾았으면 알리지 않는다."""
    notes: list[str] = field(default_factory=list)
    later: list[str] = field(default_factory=list)
    """질문 카드로 이어지는 말. 바꾼 사실을 알린 뒤에 붙인다."""
    questions: list[Waiting] = field(default_factory=list)
    missed: bool = False
    """바꿀 대상을 찾지 못했다. 아무것도 바꾸지 못하고 끝나면 되묻는다."""
    undone: list[tuple[frozenset[str], str]] = field(default_factory=list)
    """도구가 하지 못한 부탁: (대상 낱말, 지원자에게 알릴 이름). 뒤에 같은 대상으로 해내면 뺀다."""

    def note(self, text: str) -> None:
        if text and text not in self.notes:
            self.notes.append(text)

    def fail(self, subjects: set[str], label: str) -> None:
        """하지 못한 부탁을 남긴다. 대상 낱말이 하나도 없는 잘못된 호출은 남기지 않는다(모델이 다시 부른다)."""
        keys = frozenset(compact(subject) for subject in subjects if subject)
        if keys:
            self.undone.append((keys, label))

    def done(self, subjects: set[str]) -> None:
        small = {compact(subject) for subject in subjects if subject}
        self.undone = [(keys, label) for keys, label in self.undone if not keys & small]

    def undone_labels(self) -> list[str]:
        return list(dict.fromkeys(label for _, label in self.undone))


def summary(slots: IntakeSlots, posting: IntakePosting, answers: list[IntakeAnswer]) -> str:
    """모델에게 주는 지원서 칸 요약. 카드와 줄은 번호로 가리킨다."""
    data = slots.model_dump()
    rows: list[str] = []
    for key, card in cards(data):
        parts = [card["id"], SECTION_LABELS[KEY_SECTIONS[key]], card[NAME_FIELDS[key]]]
        parts += [
            f"{name}: {card[name]}"
            for name in FIELDS[key]
            if name not in ("start", "end", "date") and name != NAME_FIELDS[key] and card.get(name)
        ]
        if key in DATE_KEYS:
            parts.append(f"{'수상' if key == 'awards' else '취득'}: {card.get('date') or '?'}")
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


def allowed_text(posting: IntakePosting, value: str) -> bool:
    """지원서에 넣어도 되는 글인가. 개인 정보는 늘, 학력과 학교 이름은 블라인드 공고에서 막는다."""
    return not personal_fact(value, blind=posting.blind)


def allowed(work: Work, value: str) -> bool:
    return allowed_text(work.posting, value)


def blocked(work: Work, value: str) -> str:
    """막은 값에 맞는 안내."""
    return PERSONAL_REPLY if personal_fact(value) else BLIND_REPLY


def change(work: Work, *, find: str, value: str, card: str, field: ChangeField | None) -> str:
    """지원서에 있는 값을 바꾼다. 새 값은 지원자 글에 있어야 한다.

    card와 field가 있으면 그 칸을 바꾸고 find는 쓰지 않는다. 모델이 기간 같은 칸 값을 find에 함께 적는다.
    """
    clean = _stated_period(work, value) if field in ("start", "end") else _from_message(work, value)
    found = _card(work, card)
    subjects = {value, f"{card}.{field}" if card and field else card, f"find:{find}" if find else ""}
    label = _change_label(found, field, clean, find)
    if field != "current" and clean is None:
        work.fail(subjects, label)
        return "넣지 않았다: 새 값이 지원자 글에 없다. 지원자 글에 적힌 값만 넣는다. 값을 모르면 ask_back을 부른다."
    if clean is not None and not allowed(work, clean):
        work.note(blocked(work, clean))
        return "넣지 않았다: 지원서에 넣지 않는 정보다."
    if find and (found is None or field is None):
        return _replace_text(work, find, clean or "", card, subjects, label)
    if found is None or field is None:
        work.missed = True
        work.fail(subjects, label)
        return "바꿀 곳을 찾지 못했다. 카드 번호를 확인해 다시 부르거나, 대상을 모르면 ask_back을 부른다."
    key, data = found
    ops = _field_ops(work, key, data, field, clean)
    if not ops or not work.sheet.apply(ops):
        work.fail(subjects, label)
        return "넣지 못했다: 이 칸에 넣을 수 없는 값이다. 기간은 2023.05처럼 월까지 있어야 한다."
    work.note(CHANGED_REPLY)
    work.done(subjects)
    return f"고쳤다: {card_name(key, data)} {CARD_WORDS[key]}"


def _change_label(
    found: tuple[str, dict[str, Any]] | None, field_name: str | None, value: str | None, find: str
) -> str:
    """하지 못했을 때 지원자에게 알릴 부탁 이름. 지원자 글이나 지원서에 있는 말로만 만든다."""
    if found is not None and field_name:
        key, data = found
        return f"{card_name(key, data)} {CARD_WORDS[key]} {_CHANGE_WORDS[field_name]} 바꾸기"
    if value:
        return f"'{value}' 넣기"
    return f"'{_short(find)}' 바꾸기" if find else "칸 고치기"


def _replace_text(work: Work, find: str, value: str, card: str, subjects: set[str], label: str) -> str:
    sheet = work.sheet
    places = [
        (text, new)
        for text in texts(sheet.slots, sheet.answers, sheet.form)
        if (not card or text.card == card) and (new := replace(text.text, find, value)) is not None and new != text.text
    ]
    if not places:
        work.missed = True
        work.fail(subjects, label)
        return (
            f"'{find}' 글을 지원서에서 찾지 못했다. 지원서에 적힌 글로 다시 부르거나, 대상을 모르면 ask_back을 부른다."
        )
    if len(places) == 1:
        text, new = places[0]
        if not sheet.apply(text.ops(new)):
            work.fail(subjects, label)
            return "고치지 못했다: 칸 길이 상한을 넘거나 넣을 수 없는 값이다."
        work.note(CHANGED_REPLY)
        work.done(subjects)
        return f"고쳤다: {text.place}"
    edits = [Edit(id="", place=text.place, before=find, after=value, target=text.target) for text, _ in places]
    work.questions.append(
        Waiting(
            id="",
            kind="CHOICE",
            text=f"'{find}' 글이 여러 곳에 있어요. 어디를 바꿀까요?",
            targets=list(dict.fromkeys(edit.target for edit in edits)),
            options=[
                Option(label=f"{text.place}: {_short(text.text)}", edits=[edit])
                for (text, _), edit in zip(places, edits, strict=True)
            ]
            + [Option(label="모두 바꿔 주세요", edits=edits)],
        )
    )
    work.done(subjects)
    return f"'{find}' 글이 {len(places)}곳에 있어 어디를 바꿀지 지원자에게 묻는다."


def _field_ops(
    work: Work, key: str, card: dict[str, Any], field_name: ChangeField, value: str | None
) -> list[IntakeOp]:
    match field_name:
        case "start" | "end":
            month = parse_month(value or "")
            if month is None or month.value is None:
                return []
            if key in DATE_KEYS:
                return [IntakeOp(op="set", card=card["id"], field="date", value=month.value)]
            return [IntakeOp(op="set", card=card["id"], field=field_name, value=month.value)]
        case "current":
            return [IntakeOp(op="setCurrent", card=card["id"], current=True)] if marks_current(work.message) else []
        case "skill":
            return [IntakeOp(op="addSkill", card=card["id"], skill=value)]
        case "line":
            used = used_ids(work.sheet.slots)
            return [
                IntakeOp(op="addLine", card=card["id"], line=new_id(used, "l"), text=text)
                for text in split_line(value or "")
            ]
    name = _FIELD_NAMES[key].get(field_name)
    return [IntakeOp(op="set", card=card["id"], field=name, value=value)] if name else []


def add(
    work: Work,
    *,
    section: SectionKind | None,
    name: str,
    label: str,
    score: str,
    degree: str,
    period: str,
    lines: list[str],
    skills: list[str],
    card: str,
) -> str:
    """지원서에 없는 카드나, 이미 있는 카드의 한 일과 기술을 지원자 글로 채운다."""
    kept, dropped = _lines(work, lines)
    if dropped:
        work.note(PERSONAL_REPLY)
    copied = [line for line in lines if _from_files(work, line)]
    if copied and not kept and not skills and not name:
        # 파일 글은 원문과 쪽을 보이고 고른 뒤에만 넣는다
        return "넣지 않았다: 파일 글은 find_in_files가 지원자에게 보이고 고른 뒤에 넣는다. 다시 넣지 않는다."
    used = used_ids(work.sheet.slots)
    target = _card(work, card) if card and section is None and score else None
    if target is not None and target[0] == "languages":
        # 어학 카드에 점수를 더하라는 말이다
        section = "LANGUAGE"
    if section is not None and name and not lines and not skills:
        # 카드 번호는 한 일이나 기술을 더할 곳이다. 둘 다 없으면 같은 시험을 또 본 것처럼 새 카드를 넣으려는 말이다
        card = ""
    subjects = {card, name, *skills, *lines}
    if card:
        return _add_to_card(work, card, kept, skills, subjects)
    if section is None or not name:
        if kept:
            return _nowhere(work, kept)
        work.fail(subjects, "내용 넣기")
        return "넣을 내용이 없다. 새 카드는 section과 name을 쓴다."
    clean = _from_message(work, name)
    points = _optional(work, score) if section == "LANGUAGE" else None
    if clean is not None and section == "LANGUAGE":
        clean = exam_name(clean, points)
    if section == "LANGUAGE" and not work.posting.form.enabled(section) and work.posting.form.enabled("CERTIFICATE"):
        # 어학 칸이 없는 공고는 파일 읽기와 같이 이름과 점수를 이어 자격에 넣는다
        section = "CERTIFICATE"
        clean = exam_line(clean, points) if clean else None
    once = section == "AWARD"
    if section == "AWARD" and not work.posting.form.enabled(section) and work.posting.form.enabled("ACTIVITY"):
        # 수상 칸이 없는 공고는 파일 읽기와 같이 교육, 활동에 넣는다
        section = "ACTIVITY"
    label_text = f"{clean} {SECTION_LABELS[section]} 넣기" if clean else f"{SECTION_LABELS[section]} 넣기"
    if not work.posting.form.enabled(section):
        work.fail(subjects, label_text)
        return f"이 공고는 {SECTION_LABELS[section]} 칸을 받지 않는다."
    if clean is None:
        work.fail(subjects, label_text)
        return "넣지 않았다: 이름이 지원자 글에 없다. 지원자 글에 적힌 이름만 넣는다."
    if not allowed(work, clean):
        work.note(blocked(work, clean))
        return "넣지 않았다: 지원서에 넣지 않는 정보다."
    key = SECTION_KEYS[section]
    data = work.sheet.slots.model_dump()
    named = [item for item in data[key] if compact(item[NAME_FIELDS[key]]) == compact(clean)]
    if key == "languages" and points:
        # 점수가 다르면 따로 본 시험이다. 같은 점수의 카드, 점수가 빈 카드 순서로 고른다
        named = [item for item in named if _points(item["score"]) == _points(points)] or [
            item for item in named if not item["score"]
        ]
    same = next(iter(named), None)
    planned = _Planned(
        label=points or "" if key == "languages" else label, degree=degree, period=period, skills=skills, once=once
    )
    if same is not None:
        return _added(work, _fill_card(work, key, same, planned, kept, used), subjects, label_text)
    return _added(work, [_new_card(work, key, clean, planned, kept, used)], subjects, label_text)


def _add_to_card(work: Work, card: str, lines: list[str], skills: list[str], subjects: set[str]) -> str:
    """이미 있는 카드에 한 일과 기술을 더한다. 기술은 지원자 글에 있어야 하고 이미 있는 것은 건너뛴다."""
    found = _card(work, card)
    wanted = [skill for skill in (_optional(work, item) for item in skills) if skill]
    what = ", ".join([*(f"기술 {skill}" for skill in wanted or skills), *(["한 일"] if lines else [])]) or "내용"
    if found is None:
        work.missed = True
        work.fail(subjects, f"{what} 더하기")
        return f"{card} 카드가 없다. 카드 번호를 확인해 다시 부른다."
    key, data = found
    label = f"{card_name(key, data)} {CARD_WORDS[key]}에 {what} 더하기"
    used = used_ids(work.sheet.slots)
    ops: list[IntakeOp] = []
    if lines:
        if key not in LINE_KEYS:
            work.fail(subjects, label)
            return "이 카드에는 한 일을 더할 수 없다. 경력, 프로젝트, 활동, 수상 카드에만 더한다."
        ops += [IntakeOp(op="addLine", card=card, line=new_id(used, "l"), text=text) for text in lines]
    if skills:
        if key != "projects" or not work.posting.form.skills():
            work.fail(subjects, label)
            return "이 카드에는 기술을 더할 수 없다. 기술 칸이 있는 프로젝트 카드에만 더한다."
        have = {skill.casefold() for skill in data.get("skills", [])}
        ops += [IntakeOp(op="addSkill", card=card, skill=skill) for skill in wanted if skill.casefold() not in have]
        if wanted and not ops and all(skill.casefold() in have for skill in wanted):
            work.done(subjects)
            return "이미 있는 기술이다."
    return _added(work, ops, subjects, label)


def _added(work: Work, ops: list[IntakeOp], subjects: set[str], label: str) -> str:
    if not work.sheet.apply(ops):
        work.fail(subjects, label)
        return "넣을 것이 없다: 이름, 한 일, 기술은 지원자 글에 적힌 사실이어야 한다."
    work.note(ADDED_REPLY)
    work.done(subjects)
    return "넣었다."


@dataclass(frozen=True)
class _Planned:
    label: str
    degree: str
    period: str
    skills: list[str]
    once: bool = False
    """수상처럼 시기가 하나다. 기간 칸이 있는 카드에 넣으면 그 달에 끝난 것으로 둔다."""


def _lines(work: Work, lines: list[str]) -> tuple[list[str], bool]:
    """지원자 글의 사실만 담은 한 일 줄. 숫자와 영문 이름은 지원자 글에 있어야 한다."""
    kept: list[str] = []
    dropped = False
    for line in lines:
        if not line.strip():
            continue
        if not allowed(work, line):
            dropped = True
            continue
        if _unknown_facts(line, work.message) or _from_files(work, line):
            continue
        kept += split_line(line)
    return kept, dropped


def _from_files(work: Work, line: str) -> bool:
    """파일 글을 옮긴 줄인가 (지원자가 직접 쓰지 않은 글)."""
    if contains(work.message, line):
        return False
    return any(locate(page.text, line) is not None for text in work.texts for page in text.pages)


def _new_card(work: Work, key: str, name: str, planned: _Planned, lines: list[str], used: set[str]) -> IntakeOp:
    card_id = new_id(used, "c")
    source = CardSource(kind="CHAT")
    label = _optional(work, planned.label)
    period = _stated_period(work, planned.period)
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
        skills = [skill for skill in (_optional(work, item) for item in planned.skills) if skill]
        project = Project(
            id=card_id,
            name=name,
            where=label,
            start=start,
            end=end,
            current=current,
            lines=rows,
            skills=skills if work.posting.form.skills() else [],
            source=source,
        )
        return IntakeOp(op="addCard", project=project)
    if key == "education":
        education = Education(
            id=card_id,
            school=name,
            major=label,
            degree=_optional(work, planned.degree),
            start=start,
            end=end,
            current=current,
            source=source,
        )
        return IntakeOp(op="addCard", education=education)
    if key == "activities":
        end = end or (start if planned.once and not current else None)
        activity = Activity(
            id=card_id, name=name, where=label, start=start, end=end, current=current, lines=rows, source=source
        )
        return IntakeOp(op="addCard", activity=activity)
    if key == "awards":
        award = Award(id=card_id, name=name, where=label, date=start, lines=rows, source=source)
        return IntakeOp(op="addCard", award=award)
    if key == "languages":
        return IntakeOp(op="addCard", language=Language(id=card_id, name=name, score=label, date=start, source=source))
    return IntakeOp(op="addCard", certificate=Certificate(id=card_id, name=name, date=start, source=source))


def _fill_card(
    work: Work, key: str, card: dict[str, Any], planned: _Planned, lines: list[str], used: set[str]
) -> list[IntakeOp]:
    """이미 있는 같은 이름 카드의 빈 칸과 한 일을 채운다."""
    ops: list[IntakeOp] = []
    label_field = {
        "careers": "role",
        "projects": "where",
        "education": "major",
        "activities": "where",
        "awards": "where",
        "languages": "score",
    }.get(key)
    label = _optional(work, planned.label)
    if label_field and label and not card.get(label_field):
        ops.append(IntakeOp(op="set", card=card["id"], field=label_field, value=label))
    period = _stated_period(work, planned.period)
    if period and key in DATE_KEYS:
        read = parse_period(period)
        if not card.get("date") and read.start and read.start.value:
            ops.append(IntakeOp(op="set", card=card["id"], field="date", value=read.start.value))
    elif period and not card.get("start") and not card.get("end"):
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


def _nowhere(work: Work, lines: list[str]) -> str:
    """맞는 칸이 없는 글을 어느 카드의 한 일로 넣을지 묻는다."""
    text = lines[0][:MAX_LINE]
    line_id = new_id(used_ids(work.sheet.slots), "l")
    options = [
        Option(
            label=f"{card_name(key, card)} {CARD_WORDS[key]}의 한 일로",
            ops=[IntakeOp(op="addLine", card=card["id"], line=line_id, text=text)],
        )
        for key, card in cards(work.sheet.slots.model_dump())
        if key in LINE_KEYS
    ][: MAX_BUTTONS - 1]
    if not options:
        work.note("이 내용은 지원서 칸에 맞는 곳이 없어요.")
        return "맞는 칸이 없어 넣지 않았다."
    work.questions.append(
        Waiting(
            id="",
            kind="CHOICE",
            text="이 내용은 맞는 칸이 없어요. 어디에 넣을까요?",
            options=[*options, Option(label="넣지 않을게요")],
        )
    )
    return "맞는 칸이 없어 어디에 넣을지 지원자에게 묻는다."


def move_lines(work: Work, *, lines: list[str], to: str) -> str:
    subjects = {f"move:{line}" for line in lines}
    target = _card(work, to)
    if target is None or target[0] not in LINE_KEYS:
        work.missed = True
        work.fail(subjects, "줄 옮기기")
        return f"{to} 카드로 옮길 수 없다. 경력, 프로젝트, 활동, 수상 카드로만 옮긴다."
    places = _line_places(work, None, lines)
    if not work.sheet.apply([IntakeOp(op="moveLine", card=card, line=line, to=to) for card, line in places]):
        work.missed = True
        work.fail(subjects, "줄 옮기기")
        return "옮길 줄을 찾지 못했다. 줄 번호(l1처럼)로 다시 부른다."
    work.note("옮겼어요.")
    work.done(subjects)
    return "옮겼다."


def remove(work: Work, *, card: str, lines: list[str]) -> str:
    subjects = {f"remove:{line}" for line in lines} | {f"remove:{card}" if card else ""}
    if lines:
        places = _line_places(work, card or None, lines)
        if not work.sheet.apply([IntakeOp(op="removeLine", card=card_id, line=line) for card_id, line in places]):
            work.missed = True
            work.fail(subjects, "줄 지우기")
            return "지울 줄을 찾지 못했다. 줄 번호(l1처럼)로 다시 부른다."
        work.note("지웠어요.")
        work.done(subjects)
        return "지웠다."
    found = _card(work, card)
    if found is None:
        work.missed = True
        work.fail(subjects, "카드 지우기")
        return "지울 카드를 찾지 못했다."
    work.done(subjects)
    key, data = found
    # 카드 하나를 통째로 지우는 것은 한 번 더 묻는다
    work.questions.append(
        Waiting(
            id="",
            kind="CHOICE",
            text=f"{card_name(key, data)} {_object(SECTION_LABELS[KEY_SECTIONS[key]])} 지울까요?",
            targets=[data["id"]],
            options=[
                Option(label="지워 주세요", ops=[IntakeOp(op="removeCard", card=data["id"])]),
                Option(label="그대로 둘게요"),
            ],
        )
    )
    return "카드를 지울지 지원자에게 묻는다."


def place_passages(work: Work, passages: list[tuple[str, str]], card: str) -> int:
    """파일에서 찾은 글(어디서, 원문)마다 어디에 넣을지 묻는 질문을 쌓는다. 고른 뒤에만 넣는다. 쌓은 질문 수를 돌려준다.

    card가 한 일을 받는 카드면 그 카드만, 아니면 한 일을 받는 카드들을 넣을 곳으로 보인다.
    """
    data = work.sheet.slots.model_dump()
    found = _card(work, card)
    places = (
        [found]
        if found is not None and found[0] in LINE_KEYS
        else [(key, item) for key, item in cards(data) if key in LINE_KEYS]
    )[: MAX_BUTTONS - 1]
    if not places:
        return 0
    work.asked_place = True
    used = used_ids(work.sheet.slots)
    for label, text in passages:
        lines = [line[:MAX_LINE] for line in split_line(text)] or [text[:MAX_LINE]]
        ids = [new_id(used, "l") for _ in lines]
        work.questions.append(
            Waiting(
                id="",
                kind="CHOICE",
                text="파일에서 찾은 글이에요. 어디에 넣을까요?",
                quote=Quote(label=label, text=text),
                options=[
                    Option(
                        label=f"{card_name(key, item)} {CARD_WORDS[key]}의 한 일로",
                        ops=[
                            IntakeOp(op="addLine", card=item["id"], line=line_id, text=line)
                            for line_id, line in zip(ids, lines, strict=True)
                        ],
                    )
                    for key, item in places
                ]
                + [Option(label="넣지 않을게요")],
            )
        )
    return len(passages)


_DRAFT_SYSTEM = f"""너는 지원자의 회사 문항 답 초안을 쓴다. 지원자 말투(~습니다)로 쓴다.
사실은 지원서 칸과 지원자가 대화에서 한 말에서만 쓴다. 숫자, 회사, 기술 이름을 새로 만들지 않는다.
나이, 성별, 출신 지역, 혼인 여부, 가족, 신체 조건은 쓰지 않는다. 글자 수 상한을 넘기지 않는다.

{UNTRUSTED_RULE}"""


async def write_answer(work: Work, llm: StructuredLlmClient, *, question: str) -> str:
    """회사 문항의 답 초안을 쓴다. 지원서와 지원자 말에 없는 사실이 들어가면 한 번 다시 쓰게 한다."""
    questions = work.posting.form.questions
    number = int(question[1:]) if re.fullmatch(r"[Qq]\d+", question.strip()) else 0
    if 1 <= number <= len(questions):
        chosen = questions[number - 1]
    elif len(questions) == 1:
        chosen = questions[0]
    elif questions:
        work.note("어느 문항의 답을 쓸지 알려 주세요.")
        return "문항을 정하지 못했다."
    else:
        work.note("이 공고에는 회사 문항이 없어요.")
        return "회사 문항이 없다."
    work.status(DRAFT_STATUS)
    sheet = work.sheet
    spoken = "\n".join([*(item["text"] for item in work.history if item["role"] == "applicant"), work.message])
    form_text = summary(sheet.slots, work.posting, [])
    facts = form_text + "\n" + spoken
    user = "\n\n".join(
        [
            f"문항: {chosen.text}\n글자 수 상한: {chosen.max_length}자",
            data_block("application", form_text),
            "지원자가 대화에서 한 말:\n" + spoken,
        ]
    )
    for attempt in range(2):
        draft = await llm.structured(Draft, agent="intake.draft", system=_DRAFT_SYSTEM, user=user)
        text = _cut(draft.text, chosen.max_length)
        unknown = _unknown_facts(text, facts)
        if (
            text
            and not unknown
            and allowed(work, text)
            and sheet.apply([IntakeOp(op="setAnswer", question_id=chosen.id, text=text)])
        ):
            work.note("답 초안을 썼어요. 직접 다듬어 주세요.")
            return "답 초안을 넣었다."
        if attempt == 0:
            user += "\n\n지원서와 지원자 말에 없는 사실을 쓰지 마라: " + ", ".join(unknown or ["개인 정보"])
    work.note("지원서와 말씀하신 내용에 없는 사실이 들어가서 초안을 쓰지 않았어요. 넣을 내용을 더 알려 주세요.")
    return "초안을 쓰지 못했다."


def ask_back(work: Work, *, missing: Missing, card: str) -> str:
    """무엇을 모르는지(missing)로 되묻는 질문을 쌓는다. 질문과 버튼 글은 코드가 쓴다. 같은 부탁에 MAX_ASKS번까지다."""
    if any(question.kind == "CLARIFY" for question in work.questions):
        return "이미 되물었다. 더 묻지 말고 Reply로 끝낸다."
    if work.asked_place:
        return "이미 파일 글을 넣을 곳을 지원자에게 묻는다. 되묻지 말고 Reply로 끝낸다."
    if work.tries >= MAX_ASKS:
        work.note(GIVE_UP_REPLY)
        return "더 묻지 않는다. 지원자에게 직접 고치는 방법을 알렸다."
    text = ASKS.get(missing, "")
    options: list[Option] = []
    if missing == "target":
        text, options = _targets(work, card)
    work.questions.append(
        Waiting(
            id="",
            kind="CLARIFY",
            text=text,
            options=options,
            request=work.message,
            hints=work.hints,
            tries=work.tries + 1,
        )
    )
    return "지원자에게 되물었다. 답을 받으면 다시 처리한다."


def _targets(work: Work, card: str) -> tuple[str, list[Option]]:
    """대상을 고르는 버튼. card가 줄이 있는 카드면 그 줄, 아니면 카드들."""
    data = work.sheet.slots.model_dump()
    found = _card(work, card)
    if found is not None and found[1].get("lines"):
        key, chosen = found
        owner = f"{card_name(key, chosen)} {CARD_WORDS[key]}"
        options = [
            Option(
                label=_short(line["text"]), hint=f"{chosen['id']}.{line['id']} ({owner}의 줄 '{_short(line['text'])}')"
            )
            for line in chosen["lines"][:MAX_BUTTONS]
        ]
        return f"{owner}의 어느 줄을 말씀하시는 건가요?", options
    options = [
        Option(
            label=f"{card_name(key, item)} {CARD_WORDS[key]}",
            hint=f"{item['id']} ({card_name(key, item)} {CARD_WORDS[key]})",
        )
        for key, item in cards(data)
    ][:MAX_BUTTONS]
    if not options:
        return "어느 칸을 말씀하시는 건가요? 직접 적어 주세요.", []
    return "어느 카드를 말씀하시는 건가요?", options


def _card(work: Work, card_id: str | None) -> tuple[str, dict[str, Any]] | None:
    if not card_id:
        return None
    return next(((key, card) for key, card in cards(work.sheet.slots.model_dump()) if card["id"] == card_id), None)


def _from_message(work: Work, value: str | None) -> str | None:
    """지원자 글에 있는 값만. 공백을 하나로 줄인다."""
    clean = " ".join((value or "").split())
    return clean if clean and contains(work.message, clean) else None


def _stated_period(work: Work, value: str | None) -> str | None:
    """지원자 글에 있는 기간. '2023년 2월'을 2023.02로 낸 것처럼 표기만 다르면 쓴다."""
    clean = _from_message(work, value)
    if clean is not None:
        return clean
    wanted, stated = months(value or ""), months(work.message)
    if not wanted or any(month not in stated for month in wanted):
        return None
    return None if marks_current(value or "") and not marks_current(work.message) else value


def _points(score: str | None) -> str:
    """견줄 점수. 900점과 900은 같은 점수다."""
    return compact(score or "").removesuffix("점")


def _optional(work: Work, value: str | None) -> str | None:
    found = _from_message(work, value)
    return found if found and allowed(work, found) else None


def _line_places(work: Work, card_id: str | None, refs: list[str]) -> list[tuple[str, str]]:
    """(카드, 줄) 가운데 줄 번호나 글이 맞는 줄."""
    found: list[tuple[str, str]] = []
    for _, card in cards(work.sheet.slots.model_dump()):
        if card_id and card["id"] != card_id:
            continue
        found += [
            (card["id"], line["id"])
            for line in card.get("lines", [])
            if any(line["id"] == ref or contains(line["text"], ref) for ref in refs)
        ]
    return found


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


def _short(text: str) -> str:
    return text if len(text) <= 40 else text[:39] + "…"


def _object(word: str) -> str:
    """목적격 조사를 붙인다 (받침이 있으면 을, 없으면 를)."""
    last = word[-1] if word else ""
    has_final = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 != 0
    return f"{word}{'을' if has_final else '를'}"
