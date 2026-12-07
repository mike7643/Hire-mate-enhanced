"""읽기 결과에서 지원자에게 물어볼 점을 찾는다. 모델을 부르지 않고 정해진 틀에 원문 값을 넣어 질문을 만든다.

순서는 기간 어긋남(PERIOD_CONFLICT), 줄 주인(LINE_OWNER), 기간 빔(PERIOD_MISSING)이고 같은 종류는 화면 순서다.
선택지 값은 문서 글에서만 온다. 최대 MAX_DOUBTS개다.
"""

from collections.abc import Iterator
from typing import Any

from hiremate_ai.agents.intake.reading import Note, Read
from hiremate_ai.agents.intake.slots import NAME_FIELDS, compact
from hiremate_ai.agents.intake.types import (
    FILE_LABELS,
    Doubt,
    DoubtOption,
    FreeAnswer,
    IntakeOp,
    Quote,
)

MAX_DOUBTS = 5

_KIND_WORDS = {"careers": "경력", "projects": "프로젝트"}
_PERIOD_WORDS = {"careers": "재직 기간", "projects": "진행 기간"}
_CURRENT_OPTIONS = {"careers": "지금 다니고 있어요", "projects": "지금 진행 중이에요"}


def find_doubts(read: Read) -> list[Doubt]:
    """확인할 점을 순서대로 최대 MAX_DOUBTS개."""
    data = read.slots.model_dump()
    found = [*_conflicts(data, read.notes), *_owners(data, read), *_missing(data, read.notes)]
    return [doubt.model_copy(update={"id": f"d{number}"}) for number, doubt in enumerate(found[:MAX_DOUBTS], 1)]


def period_text(card: dict[str, Any]) -> str:
    """카드 기간을 화면 글로. 예: 2021.03 ~ 현재."""
    start = card.get("start") or "?"
    end = "현재" if card.get("current") else card.get("end") or "?"
    return f"{start} ~ {end}"


def card_name(key: str, card: dict[str, Any]) -> str:
    return str(card.get(NAME_FIELDS[key]) or "")


def _cards(data: dict[str, Any], key: str) -> Iterator[dict[str, Any]]:
    yield from data[key]


def _period_ops(card: str, source: dict[str, Any]) -> list[IntakeOp]:
    """source 카드의 기간을 card에 그대로 넣는 변경. 끝부터 비워 시작과 끝의 순서 검사에 걸리지 않게 한다."""
    ops = [
        IntakeOp(op="setCurrent", card=card, current=False),
        IntakeOp(op="set", card=card, field="end", value=None),
        IntakeOp(op="set", card=card, field="start", value=source.get("start")),
    ]
    if source.get("current"):
        ops.append(IntakeOp(op="setCurrent", card=card, current=True))
    elif source.get("end"):
        ops.append(IntakeOp(op="set", card=card, field="end", value=source["end"]))
    return ops


def _same_period(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (left.get("start"), left.get("end"), bool(left.get("current"))) == (
        right.get("start"),
        right.get("end"),
        bool(right.get("current")),
    )


def _has_period(card: dict[str, Any]) -> bool:
    return bool(card.get("start") or card.get("end") or card.get("current"))


def _conflicts(data: dict[str, Any], notes: dict[str, Note]) -> Iterator[Doubt]:
    projects = list(_cards(data, "projects"))
    resume = [card for card in projects if notes[card["id"]].document == "RESUME"]
    portfolio = [card for card in projects if notes[card["id"]].document == "PORTFOLIO"]
    for left in resume:
        for right in portfolio:
            if compact(left["name"]) != compact(right["name"]):
                continue
            if not _has_period(left) or not _has_period(right) or _same_period(left, right):
                continue
            both = [left["id"], right["id"]]
            yield Doubt(
                id="",
                kind="PERIOD_CONFLICT",
                text=f"{left['name']} 기간이 이력서와 포트폴리오에서 달라요. 어느 쪽이 맞나요?",
                targets=[f"{card}.period" for card in both],
                options=[
                    DoubtOption(
                        label=f"{FILE_LABELS[notes[source['id']].document]}: {period_text(source)}",
                        ops=[op for card in both for op in _period_ops(card, source)],
                    )
                    for source in (left, right)
                ],
            )
    careers = list(_cards(data, "careers"))
    for project in projects:
        where = project.get("where")
        career = next((card for card in careers if where and compact(card["company"]) == compact(where)), None)
        if career is None or not career.get("start") or not project.get("start"):
            continue
        before = project["start"] < career["start"]
        project_end = project.get("end") or (project["start"] if not project.get("current") else None)
        after = (
            not career.get("current")
            and career.get("end") is not None
            and (project_end is None or project_end > career["end"])
        )
        if not before and not after:
            continue
        yield Doubt(
            id="",
            kind="PERIOD_CONFLICT",
            text=(
                f"{project['name']} 기간({period_text(project)})이 {career['company']} 재직 기간"
                f"({period_text(career)}) 밖이에요. 맞나요?"
            ),
            targets=[f"{project['id']}.period"],
            options=[
                DoubtOption(label="맞아요"),
                DoubtOption(
                    label="기간을 비울게요",
                    ops=[
                        IntakeOp(op="setCurrent", card=project["id"], current=False),
                        IntakeOp(op="set", card=project["id"], field="end", value=None),
                        IntakeOp(op="set", card=project["id"], field="start", value=None),
                    ],
                ),
            ],
        )


def _owners(data: dict[str, Any], read: Read) -> Iterator[Doubt]:
    for key in ("careers", "projects"):
        cards = list(_cards(data, key))
        for card in cards:
            note = read.notes[card["id"]]
            for line_id, other in note.unsure:
                line = next((line for line in card["lines"] if line["id"] == line_id), None)
                if line is None:
                    continue
                block = read.lines.get(line_id)
                label = FILE_LABELS[note.document] + (f" {block.pages[0]}쪽" if block and block.pages else "")
                options = [DoubtOption(label="맞아요")]
                target = _other(key, cards, card, other, note)
                if target is not None:
                    options.append(
                        DoubtOption(
                            label=f"{card_name(key, target)} {_kind(key)}",
                            ops=[IntakeOp(op="moveLine", card=card["id"], line=line_id, to=target["id"])],
                        )
                    )
                options.append(
                    DoubtOption(label="지워 주세요", ops=[IntakeOp(op="removeLine", card=card["id"], line=line_id)])
                )
                yield Doubt(
                    id="",
                    kind="LINE_OWNER",
                    text=f"이 줄을 {card_name(key, card)} {_KIND_WORDS[key]}에 넣었어요. 맞나요?",
                    quote=Quote(label=label, text=line["text"]),
                    targets=[f"{card['id']}.{line_id}"],
                    options=options,
                )


def _kind(key: str) -> str:
    return "경력이에요" if key == "careers" else "프로젝트예요"


def _other(
    key: str, cards: list[dict[str, Any]], card: dict[str, Any], other: str | None, note: Note
) -> dict[str, Any] | None:
    """다른 후보 카드. 같은 문서의 카드를 먼저 찾는다."""
    if not other:
        return None
    named = [item for item in cards if item is not card and compact(card_name(key, item)) == compact(other)]
    return next((item for item in named if (item.get("source") or {}).get("kind") == note.document), None) or next(
        iter(named), None
    )


def _missing(data: dict[str, Any], notes: dict[str, Note]) -> Iterator[Doubt]:
    for key in ("careers", "projects"):
        for card in _cards(data, key):
            note = notes[card["id"]]
            name = card_name(key, card)
            if note.start_year and not card.get("start"):
                yield Doubt(
                    id="",
                    kind="PERIOD_MISSING",
                    text=f"{name} 시작이 {note.start_year}년으로만 적혀 있어요. 몇 월부터였나요?",
                    targets=[f"{card['id']}.period"],
                    options=[
                        DoubtOption(
                            label=f"{note.start_year}.01로 둘게요",
                            ops=[IntakeOp(op="set", card=card["id"], field="start", value=f"{note.start_year}.01")],
                        )
                    ],
                    free=FreeAnswer(card=card["id"], field="start"),
                )
            if card.get("current") or card.get("end"):
                continue
            if note.end_year:
                end = f"{note.end_year}.12"
                options = (
                    [
                        DoubtOption(
                            label=f"{end}로 둘게요", ops=[IntakeOp(op="set", card=card["id"], field="end", value=end)]
                        )
                    ]
                    if not card.get("start") or card["start"] <= end
                    else []
                )
                yield Doubt(
                    id="",
                    kind="PERIOD_MISSING",
                    text=f"{name} 끝이 {note.end_year}년으로만 적혀 있어요. 몇 월까지였나요?",
                    targets=[f"{card['id']}.period"],
                    options=options,
                    free=FreeAnswer(card=card["id"], field="end"),
                )
            elif card.get("start") or note.start_year:
                yield Doubt(
                    id="",
                    kind="PERIOD_MISSING",
                    text=f"{name} {_PERIOD_WORDS[key]}의 끝이 적혀 있지 않아요. 언제까지였나요?",
                    targets=[f"{card['id']}.period"],
                    options=[
                        DoubtOption(
                            label=_CURRENT_OPTIONS[key],
                            ops=[IntakeOp(op="setCurrent", card=card["id"], current=True)],
                        )
                    ],
                    free=FreeAnswer(card=card["id"], field="end"),
                )
