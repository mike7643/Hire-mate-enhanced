"""지원서 칸 변경(IntakeOp)을 칸 값에 적용한다. 화면과 같은 규칙으로, 적용할 수 없는 변경은 건너뛴다.

꺼진 칸, 없는 카드나 줄, 형식이 틀린 기간, 길이 상한을 넘는 값, 끝이 시작보다 앞선 기간은 적용하지 않는다.
상한은 backend ApplicationContent와 같다. 더하거나 옮기는 변경의 index는 들어갈 자리이고, 비거나 길이를 넘으면 맨 뒤다.
"""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from hiremate_ai.agents.intake.types import FormSpec, IntakeAnswer, IntakeOp, IntakeSlots

PERIOD = re.compile(r"^(19|20)\d{2}\.(0[1-9]|1[0-2])$")
MAX_CARDS = {
    "careers": 20,
    "projects": 30,
    "education": 10,
    "activities": 20,
    "awards": 20,
    "certificates": 30,
    "languages": 10,
}
MAX_LINES = 40
MAX_LINE = 300
MAX_SKILLS = 20
MAX_SKILL = 50
MAX_NAME = 100
MAX_LABEL = 50
MAX_TEAM = 20

SECTION_KEYS = {
    "CAREER": "careers",
    "PROJECT": "projects",
    "EDUCATION": "education",
    "ACTIVITY": "activities",
    "AWARD": "awards",
    "CERTIFICATE": "certificates",
    "LANGUAGE": "languages",
}
KEY_SECTIONS = {key: kind for kind, key in SECTION_KEYS.items()}
NAME_FIELDS = {
    "careers": "company",
    "projects": "name",
    "education": "school",
    "activities": "name",
    "awards": "name",
    "certificates": "name",
    "languages": "name",
}
# 한 일(내용) 줄을 가진 칸
LINE_KEYS = ("careers", "projects", "activities", "awards")
# 기간 대신 취득, 수상 시기(date) 하나만 가진 칸
DATE_KEYS = ("awards", "certificates", "languages")
# 칸마다 글 칸과 길이 상한. None은 기간(YYYY.MM)이다.
FIELDS: dict[str, dict[str, int | None]] = {
    "careers": {"company": MAX_NAME, "role": MAX_LABEL, "start": None, "end": None},
    "projects": {"name": MAX_NAME, "where": MAX_LABEL, "team": MAX_TEAM, "start": None, "end": None},
    "education": {"school": MAX_NAME, "major": MAX_NAME, "degree": MAX_LABEL, "start": None, "end": None},
    "activities": {"name": MAX_NAME, "where": MAX_LABEL, "start": None, "end": None},
    "awards": {"name": MAX_NAME, "where": MAX_LABEL, "date": None},
    "certificates": {"name": MAX_NAME, "date": None},
    "languages": {"name": MAX_NAME, "score": MAX_LABEL, "date": None},
}
_OP_CARDS = {
    "career": "careers",
    "project": "projects",
    "education": "education",
    "activity": "activities",
    "award": "awards",
    "certificate": "certificates",
    "language": "languages",
}
_SPACE = re.compile(r"\s+")


def compact(text: str) -> str:
    """공백과 대소문자를 무시하고 견줄 글."""
    return _SPACE.sub("", unicodedata.normalize("NFKC", text)).casefold()


def same_letters(a: str, b: str) -> bool:
    """두 글이 공백만 다른가. NFKC로 맞추고 공백을 뺀 뒤 대소문자까지 같아야 한다."""
    return _SPACE.sub("", unicodedata.normalize("NFKC", a)) == _SPACE.sub("", unicodedata.normalize("NFKC", b))


_MARKS = str.maketrans({**dict.fromkeys("‘’‛′`", "'"), **dict.fromkeys("“”‟″", '"'), **dict.fromkeys("‐‑‒–—−", "-")})


def loose(text: str) -> str:
    """compact에 더해 따옴표와 줄표의 모양도 무시한 글. 모델은 원문의 ‘ ’를 ' '로 옮겨 적는다."""
    return compact(text.translate(_MARKS))


def contains(haystack: str, needle: str) -> bool:
    """needle이 haystack에 있는가 (공백, 대소문자, 따옴표와 줄표의 모양 무시). 빈 글은 없다고 본다."""
    small = loose(needle)
    return bool(small) and small in loose(haystack)


def exam_name(name: str, score: str | None) -> str:
    """어학 시험 이름 끝에 함께 적힌 점수를 뗀 이름. 'TOEIC 900'과 900이면 TOEIC이다. 붙여 쓴 글은 그대로 둔다."""
    if not score:
        return name
    cut = re.sub(rf"\s+[(\[]?{re.escape(score)}[)\]]?$", "", name)
    return cut.strip() or name


def exam_line(name: str, score: str | None) -> str:
    """어학 시험을 한 줄로."""
    return f"{name} {score}" if score else name


@dataclass(frozen=True)
class Applied:
    slots: IntakeSlots
    answers: list[IntakeAnswer]
    ops: list[IntakeOp]


def cards(data: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """(칸 키, 카드) 화면 순서대로."""
    for key in SECTION_KEYS.values():
        for card in data[key]:
            yield key, card


def used_ids(slots: IntakeSlots) -> set[str]:
    data = slots.model_dump()
    ids = {card["id"] for _, card in cards(data)}
    ids |= {line["id"] for _, card in cards(data) for line in card.get("lines", [])}
    return ids


def new_id(used: set[str], prefix: str) -> str:
    """used에 없는 prefix 번호 ID. 고른 ID를 used에 더한다."""
    number = 1
    while f"{prefix}{number}" in used:
        number += 1
    used.add(f"{prefix}{number}")
    return f"{prefix}{number}"


def card_label(key: str, card: dict[str, Any]) -> str:
    """카드를 부르는 이름. 어학은 같은 시험의 카드가 여럿일 수 있어 점수를 붙인다."""
    return exam_line(str(card.get(NAME_FIELDS[key]) or ""), card.get("score"))


def apply_ops(slots: IntakeSlots, answers: list[IntakeAnswer], ops: list[IntakeOp], form: FormSpec) -> Applied:
    """적용할 수 있는 변경만 차례로 적용한다. 적용한 변경 목록을 함께 돌려준다."""
    data = slots.model_dump()
    texts = {answer.question_id: answer.text for answer in answers}
    applied = [op for op in ops if _apply(data, texts, op, form)]
    order = [question.id for question in form.questions]
    kept = [question_id for question_id in order if question_id in texts]
    kept += [question_id for question_id in texts if question_id not in order]
    return Applied(
        IntakeSlots.model_validate(data),
        [IntakeAnswer(question_id=question_id, text=texts[question_id]) for question_id in kept],
        applied,
    )


def insert[T](items: list[T], item: T, index: int | None) -> None:
    """index 자리에 넣는다. 비었거나 길이를 넘거나 음수면 맨 뒤다."""
    if index is None or not 0 <= index < len(items):
        items.append(item)
    else:
        items.insert(index, item)


def _find(data: dict[str, Any], card_id: str | None) -> tuple[str, dict[str, Any]] | None:
    return next(((key, card) for key, card in cards(data) if card["id"] == card_id), None)


def _apply(data: dict[str, Any], texts: dict[str, str], op: IntakeOp, form: FormSpec) -> bool:
    if op.op == "setAnswer":
        question = next((question for question in form.questions if question.id == op.question_id), None)
        text = (op.text or "").strip()
        if question is None or len(text) > question.max_length:
            return False
        if not text:
            # 빈 글은 답을 비운다 (첫 초안을 되돌릴 때)
            return texts.pop(question.id, None) is not None
        texts[question.id] = text
        return True
    if op.op == "addCard":
        return _add_card(data, op, form)
    found = _find(data, op.card)
    if found is None:
        return False
    key, card = found
    match op.op:
        case "set":
            return _set(key, card, op.field, op.value)
        case "setCurrent":
            if key in DATE_KEYS or op.current is None:
                return False
            card["current"] = op.current
            if op.current:
                card["end"] = None
            return True
        case "removeCard":
            data[key].remove(card)
            return True
        case "setLine" | "addLine" | "removeLine" | "moveLine":
            return _line(data, key, card, op)
        case "addSkill" | "removeSkill":
            return _skill(key, card, op, form)
    return False


def _set(key: str, card: dict[str, Any], field: str | None, value: str | None) -> bool:
    limits = FIELDS[key]
    if field not in limits:
        return False
    clean = value.strip() if value is not None else None
    if not clean:
        if field == NAME_FIELDS[key]:
            return False
        card[field] = None
        return True
    limit = limits[field]
    if limit is None and not PERIOD.match(clean) or limit is not None and len(clean) > limit:
        return False
    before = card[field]
    card[field] = clean
    if card.get("start") and card.get("end") and card["end"] < card["start"]:
        card[field] = before
        return False
    if field == "end":
        card["current"] = False
    return True


def _line(data: dict[str, Any], key: str, card: dict[str, Any], op: IntakeOp) -> bool:
    if key not in LINE_KEYS:
        return False
    lines: list[dict[str, Any]] = card["lines"]
    line = next((line for line in lines if line["id"] == op.line), None)
    text = (op.text or "").strip()
    if op.op == "addLine":
        ids = {item["id"] for _, other in cards(data) for item in other.get("lines", [])}
        if line is not None or not op.line or op.line in ids or not text or len(text) > MAX_LINE:
            return False
        if len(lines) >= MAX_LINES:
            return False
        insert(lines, {"id": op.line, "text": text}, op.index)
        return True
    if line is None:
        return False
    if op.op == "setLine":
        if not text or len(text) > MAX_LINE:
            return False
        line["text"] = text
        return True
    if op.op == "removeLine":
        lines.remove(line)
        return True
    target = _find(data, op.to)
    if target is None or target[0] not in LINE_KEYS or target[1] is card:
        return False
    if len(target[1]["lines"]) >= MAX_LINES:
        return False
    lines.remove(line)
    insert(target[1]["lines"], line, op.index)
    return True


def _skill(key: str, card: dict[str, Any], op: IntakeOp, form: FormSpec) -> bool:
    if key != "projects" or not op.skill:
        return False
    skill = op.skill.strip()
    skills: list[str] = card["skills"]
    same = next((value for value in skills if value.casefold() == skill.casefold()), None)
    if op.op == "removeSkill":
        if same is None:
            return False
        skills.remove(same)
        return True
    if not form.skills() or same is not None or not skill or len(skill) > MAX_SKILL or len(skills) >= MAX_SKILLS:
        return False
    insert(skills, skill, op.index)
    return True


def _add_card(data: dict[str, Any], op: IntakeOp, form: FormSpec) -> bool:
    given = [(name, getattr(op, name)) for name in _OP_CARDS if getattr(op, name) is not None]
    if len(given) != 1:
        return False
    name, model = given[0]
    key = _OP_CARDS[name]
    if not form.enabled(KEY_SECTIONS[key]) or len(data[key]) >= MAX_CARDS[key]:
        return False
    card = model.model_dump()
    ids = {item["id"] for _, item in cards(data)} | {
        line["id"] for _, item in cards(data) for line in item.get("lines", [])
    }
    line_ids = [line["id"] for line in card.get("lines", [])]
    if card["id"] in ids or any(line_id in ids for line_id in line_ids) or len(set(line_ids)) != len(line_ids):
        return False
    if not _valid_card(key, card, form):
        return False
    insert(data[key], card, op.index)
    return True


def _valid_card(key: str, card: dict[str, Any], form: FormSpec) -> bool:
    for field, limit in FIELDS[key].items():
        value = card.get(field)
        if field == NAME_FIELDS[key] and not (value or "").strip():
            return False
        if value is None:
            continue
        if limit is None and not PERIOD.match(value) or limit is not None and len(value) > limit:
            return False
    if card.get("start") and card.get("end") and card["end"] < card["start"]:
        return False
    lines = card.get("lines", [])
    if len(lines) > MAX_LINES or any(not line["text"].strip() or len(line["text"]) > MAX_LINE for line in lines):
        return False
    skills = card.get("skills", [])
    if skills and not form.skills():
        return False
    return len(skills) <= MAX_SKILLS and all(0 < len(skill) <= MAX_SKILL for skill in skills)
