"""포트폴리오, 경험기술서의 쪽 하나를 마크다운 글로 만든다.

칸에 나눠 넣지 않고 쪽의 제목, 목록, 표, 그림 설명을 원래 자리에 둔다. 지원자가 이 글을 원본 쪽과 견줘 고쳐서 내고,
담당자와 분석이 같은 글을 읽는다. 쓰는 문법은 backend `PageMarkdown`, 화면 `PageMarkdownView`가 읽는 것과 같다.
"""

from collections.abc import Iterable, Sequence
from typing import Protocol

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake.pages import BlockKind

MAX_PAGE_TEXT = 10000
"""쪽 하나의 글 상한. backend ApplicationContent와 같다."""
FIGURE_HEAD = "> **그림 설명**\n>\n"
_LIST = ("bullet", "sub_bullet")


class Written(Protocol):
    @property
    def text(self) -> str: ...
    @property
    def heading(self) -> int | None: ...
    @property
    def figure(self) -> bool: ...
    @property
    def kind(self) -> BlockKind: ...


def page_markdown(blocks: Iterable[Written], *, blind: bool) -> str:
    """쪽의 블록을 순서대로 적은 글. 개인 정보가 적힌 블록은 뺀다. 상한을 넘으면 넘는 블록부터 버린다."""
    kept = [block for block in blocks if block.text.strip() and not personal_fact(block.text, blind=blind)]
    text = ""
    at = 0
    while at < len(kept):
        block = kept[at]
        end = at + 1
        if _table(block):
            while end < len(kept) and _table(kept[end]):
                end += 1
            part = _rows(kept[at:end])
        else:
            part = _line(block)
        gap = "\n" if at and _listed(block) and _listed(kept[at - 1]) else "\n\n"
        if len(text) + len(gap) + len(part) > MAX_PAGE_TEXT:
            break
        text = f"{text}{gap}{part}" if text else part
        at = end
    return text


def _table(block: Written) -> bool:
    return block.kind == "table_row" and block.heading is None and not block.figure


def _listed(block: Written) -> bool:
    return block.kind in _LIST and block.heading is None and not block.figure


def _line(block: Written) -> str:
    text = " ".join(block.text.split())
    if block.figure:
        return f"{FIGURE_HEAD}> {text}"
    if block.heading is not None:
        return f"{'##' if block.heading == 1 else '###'} {text}"
    if not _listed(block):
        return text
    number, _, rest = text.partition(" ")
    mark = text if rest and number[:-1].isdecimal() and number[-1] == "." else f"- {text}"
    return f"    {mark}" if block.kind == "sub_bullet" else mark


def _rows(blocks: Sequence[Written]) -> str:
    """표 하나. 첫 줄을 머리글로 두고 칸 수를 가장 긴 줄에 맞춘다."""
    rows = [[cell.strip() for cell in block.text.split("|")] for block in blocks]
    width = max(len(row) for row in rows)
    lines = ["| " + " | ".join(row + [""] * (width - len(row))) + " |" for row in rows]
    return "\n".join([lines[0], "|" + " --- |" * width, *lines[1:]])
