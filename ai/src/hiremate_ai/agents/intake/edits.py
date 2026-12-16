"""수정안: 오타와 띄어쓰기 찾기, 지원자가 고른 수정안 넣기.

모델은 글 번호, 틀린 부분(before), 고친 글(after)만 낸다. 코드가 원문에 그대로 있는지, 숫자가 그대로인지, 다시 쓰기가
아닌지, 개인 정보 제한과 칸 길이 상한을 지키는지 확인하고 맞지 않으면 버린다. 이름 칸(회사, 학교, 프로젝트, 활동,
자격, 어학 시험 이름과 소속, 기술)이나 글 안의 영문 낱말, 카드 이름을 바꾸는 수정안은 카드에 넣지 않고 하나씩 묻는다.
수정안은 고르는 순간의 칸 값에 넣는다. 그사이 글이 바뀌어 before가 없으면 넣지 않는다.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake.slots import FIELDS, MAX_LINE, MAX_SKILL, NAME_FIELDS, card_label, cards, compact
from hiremate_ai.agents.intake.types import Edit, FormSpec, IntakeAnswer, IntakeOp, IntakePosting, IntakeSlots
from hiremate_ai.agents.intake.undo import Sheet
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

MAX_EDITS = 10
"""수정안 카드에 한 번에 보이는 수."""
MAX_NAMES = 3
"""이름 수정안을 한 번에 묻는 수."""
TYPO_CHARS = 16000
"""모델에게 한 번에 보이는 글의 상한."""
MAX_BEFORE = 40
TYPO_STATUS = "오타를 찾고 있어요"

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")
CARD_WORDS = {
    "careers": "경력",
    "projects": "프로젝트",
    "education": "학력",
    "activities": "활동",
    "awards": "수상",
    "certificates": "자격",
    "languages": "어학",
}
_FIELD_WORDS = {
    ("careers", "company"): "회사 이름",
    ("careers", "role"): "직무",
    ("projects", "name"): "프로젝트 이름",
    ("projects", "where"): "소속",
    ("projects", "team"): "팀",
    ("education", "school"): "학교 이름",
    ("education", "major"): "전공",
    ("education", "degree"): "학위",
    ("activities", "name"): "과정 이름",
    ("activities", "where"): "기관",
    ("awards", "name"): "수상 이름",
    ("awards", "where"): "기관",
    ("certificates", "name"): "자격 이름",
    ("languages", "name"): "시험 이름",
    ("languages", "score"): "점수나 등급",
}


class Typo(BaseModel):
    text: int = Field(description="글 번호")
    before: str = Field(description="틀린 부분. 글에 적힌 그대로")
    after: str = Field(description="고친 글")


class Typos(BaseModel):
    items: list[Typo] = Field(default_factory=list, max_length=30, description="고칠 곳. 없으면 빈 목록")


@dataclass(frozen=True)
class Text:
    """수정안을 넣을 수 있는 글 하나."""

    target: str
    place: str
    text: str
    limit: int
    name: bool
    kind: Literal["field", "line", "skill", "answer"]
    card: str | None = None
    field: str | None = None
    index: int | None = None

    def ops(self, new: str) -> list[IntakeOp]:
        match self.kind:
            case "field":
                return [IntakeOp(op="set", card=self.card, field=self.field, value=new)]
            case "line":
                return [IntakeOp(op="setLine", card=self.card, line=self.field, text=new)]
            case "skill":
                return [
                    IntakeOp(op="removeSkill", card=self.card, skill=self.text),
                    IntakeOp(op="addSkill", card=self.card, skill=new, index=self.index),
                ]
        return [IntakeOp(op="setAnswer", question_id=self.field, text=new)]


@dataclass(frozen=True)
class Found:
    edits: list[Edit]
    """수정안 카드에 넣을 것 (e1부터)."""
    names: list[Edit]
    """하나씩 물을 이름 수정안."""
    more: bool
    """상한을 넘어 다 보이지 못했다."""
    dropped: int = 0
    """모델이 냈지만 코드 확인에서 버린 수."""


def texts(slots: IntakeSlots, answers: list[IntakeAnswer], form: FormSpec) -> list[Text]:
    """칸의 글과 회사 문항 답을 화면 순서대로. 기간은 넣지 않는다."""
    found: list[Text] = []
    for key, card in cards(slots.model_dump()):
        owner = f"{card_label(key, card)} {CARD_WORDS[key]}의"
        for field_name, limit in FIELDS[key].items():
            value = card.get(field_name)
            if limit is None or not value:
                continue
            found.append(
                Text(
                    target=f"{card['id']}.{field_name}",
                    place=f"{owner} {_FIELD_WORDS[(key, field_name)]}",
                    text=value,
                    limit=limit,
                    name=field_name in (NAME_FIELDS[key], "where"),
                    kind="field",
                    card=card["id"],
                    field=field_name,
                )
            )
        found += [
            Text(
                target=f"{card['id']}.{line['id']}",
                place=f"{owner} 한 일",
                text=line["text"],
                limit=MAX_LINE,
                name=False,
                kind="line",
                card=card["id"],
                field=line["id"],
            )
            for line in card.get("lines", [])
        ]
        if form.skills():
            found += [
                Text(
                    target=f"{card['id']}.skills",
                    place=f"{owner} 기술",
                    text=skill,
                    limit=MAX_SKILL,
                    name=True,
                    kind="skill",
                    card=card["id"],
                    index=index,
                )
                for index, skill in enumerate(card.get("skills", []))
            ]
    written = {answer.question_id: answer.text for answer in answers}
    found += [
        Text(
            target=f"answers.{question.id}",
            place=f"회사 문항 {number}번 답",
            text=written[question.id],
            limit=question.max_length,
            name=False,
            kind="answer",
            field=question.id,
        )
        for number, question in enumerate(form.questions, 1)
        if written.get(question.id)
    ]
    return found


def replace(text: str, before: str, after: str) -> str | None:
    """text의 before를 모두 after로. 글 전체가 before면(공백, 대소문자 무시) after다. 바꿀 수 없으면 None.

    before가 여러 번 있으면 모두 같은 낱말일 때만 바꾼다. 낱말 일부만 걸려 멀쩡한 글이 바뀌지 않게 한다.
    수정안을 확인할 때와 넣을 때 같은 함수를 써서 바뀌는 글이 같다.
    """
    if not before:
        return None
    if compact(text) == compact(before):
        return after
    count = text.count(before)
    if count == 0 or (count > 1 and not _same_words(text, before)):
        return None
    return text.replace(before, after)


def _same_words(text: str, before: str) -> bool:
    """before가 나오는 곳마다 낱말 처음에서 시작하고, before가 걸친 낱말이 모두 같은가."""
    words: set[str] = set()
    start = 0
    while (index := text.find(before, start)) != -1:
        if index > 0 and text[index - 1].isalnum():
            return False
        end = index + len(before)
        while end < len(text) and not text[end].isspace():
            end += 1
        words.add(text[index:end])
        start = index + len(before)
    return len(words) == 1


def fix(sheet: Sheet, edit: Edit, after: str | None = None) -> list[IntakeOp] | None:
    """수정안을 지금 칸 값에 넣는 변경. after를 주면 그 글로 넣는다. 그사이 글이 바뀌어 넣을 수 없으면 None."""
    new_text = edit.after if after is None else after
    for text in texts(sheet.slots, sheet.answers, sheet.form):
        if text.target != edit.target:
            continue
        new = replace(text.text, edit.before, new_text)
        if new is not None and new != text.text:
            return text.ops(new)
    return None


async def find_typos(
    llm: StructuredLlmClient,
    posting: IntakePosting,
    slots: IntakeSlots,
    answers: list[IntakeAnswer],
    status: Callable[[str], None],
) -> Found:
    """칸의 글과 회사 문항 답에서 오타와 띄어쓰기 수정안을 찾는다. 어학 점수는 보지 않는다.

    모델 호출이 실패하면 예외를 그대로 낸다.
    """
    checked = [text for text in texts(slots, answers, posting.form) if text.field != "score"]
    shown: list[Text] = []
    size = 0
    for text in checked:
        size += len(text.text)
        if size > TYPO_CHARS:
            break
        shown.append(text)
    cut = len(shown) < len(checked)
    status(TYPO_STATUS)
    numbered = "\n".join(f"{number}. [{text.place}] {text.text}" for number, text in enumerate(shown, 1))
    result = await llm.structured(
        Typos, agent="intake.typos", system=_TYPO_SYSTEM, user=data_block("application", numbered)
    )
    names = _names(slots)
    edits: list[Edit] = []
    asks: list[Edit] = []
    seen: set[tuple[str, str]] = set()
    valid = [typo for typo in result.items if 1 <= typo.text <= len(shown)]
    dropped = len(result.items) - len(valid)
    for typo in sorted(valid, key=lambda typo: (typo.text, shown[typo.text - 1].text.find(typo.before))):
        text = shown[typo.text - 1]
        edit = _check(typo, text, posting.blind)
        if edit is None:
            dropped += 1
            continue
        if (text.target, edit.before) in seen:
            continue
        seen.add((text.target, edit.before))
        new = replace(text.text, edit.before, edit.after) or ""
        if text.name or _latin(edit.before) != _latin(edit.after) or _named(text.text, names) != _named(new, names):
            asks.append(edit)
        else:
            edits.append(edit)
    return Found(
        edits=[edit.model_copy(update={"id": f"e{number}"}) for number, edit in enumerate(edits[:MAX_EDITS], 1)],
        names=asks[:MAX_NAMES],
        more=cut or len(edits) > MAX_EDITS or len(asks) > MAX_NAMES,
        dropped=dropped,
    )


_TYPO_SYSTEM = f"""너는 지원서 글에서 오타와 띄어쓰기가 틀린 곳을 찾는다.
- 글마다 번호가 있다. 틀린 곳마다 글 번호(text), 틀린 부분(before), 고친 글(after)을 낸다.
- before는 글에 적힌 그대로 짧게 옮긴다. 같은 글에 같은 글자가 또 있으면 앞뒤 글자를 붙여 한 곳만 가리킨다.
- 오타, 맞춤법, 띄어쓰기만 고친다. 문장을 다듬거나 다시 쓰지 않는다. 숫자는 고치지 않는다.
- 고칠 곳이 없으면 빈 목록을 낸다.

{UNTRUSTED_RULE}"""


def _check(typo: Typo, text: Text, blind: bool) -> Edit | None:
    """모델이 낸 수정안 하나를 확인한다. 맞지 않으면 None."""
    before, after = typo.before.strip(), typo.after.strip()
    if not before or not after or before == after or len(before) > MAX_BEFORE:
        return None
    if _NUMBER.findall(before) != _NUMBER.findall(after):
        return None
    # 오타는 몇 글자만 바뀐다. 더 바뀌면 다시 쓰기다
    if _distance(before, after) > min(4, len(before) // 2 + 1):
        return None
    new = replace(text.text, before, after)
    if new is None or len(new) > text.limit:
        return None
    if personal_fact(after, blind=blind) or (
        personal_fact(new, blind=blind) and not personal_fact(text.text, blind=blind)
    ):
        return None
    return Edit(id="", place=text.place, before=before, after=after, target=text.target)


def _names(slots: IntakeSlots) -> set[str]:
    """카드 이름, 소속과 기술 (공백, 대소문자 무시)."""
    found: set[str] = set()
    for key, card in cards(slots.model_dump()):
        found |= {compact(card[field]) for field in (NAME_FIELDS[key], "where") if card.get(field)}
        found |= {compact(skill) for skill in card.get("skills", [])}
    return {name for name in found if name}


def _named(text: str, names: set[str]) -> set[str]:
    small = compact(text)
    return {name for name in names if name in small}


def _latin(text: str) -> list[str]:
    return _LATIN.findall(text)


def _distance(left: str, right: str) -> int:
    """글자 편집 거리."""
    previous = list(range(len(right) + 1))
    for row, a in enumerate(left, 1):
        current = [row]
        for column, b in enumerate(right, 1):
            current.append(min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + (a != b)))
        previous = current
    return previous[-1]
