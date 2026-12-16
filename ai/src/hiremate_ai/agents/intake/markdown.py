"""OpenDocKit이 낸 쪽별 마크다운을 파일 읽기 블록(제목 단계 포함)으로 나눈다. 모델은 부르지 않는다."""

import re
from dataclasses import dataclass

from hiremate_ai.agents.intake.pages import BlockKind

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(?:[•\-*]|\d{1,2}[.)])\s+")
_IMAGE = "[Image]"
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_STRONG = re.compile(r"(\*\*|__)(.+?)\1")
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")
_TABLE_RULE = re.compile(r"^\|?[\s:|-]+\|?$")


@dataclass(frozen=True)
class MarkdownBlock:
    text: str
    page: int
    heading: int | None
    """제목 단계(# 개수). 제목이 아니면 None."""
    kind: BlockKind = "paragraph"


def markdown_blocks(pages: list[tuple[int, str]]) -> list[MarkdownBlock]:
    """(쪽 번호, 그 쪽 마크다운)을 블록으로 나눈다.

    제목 줄은 단계를 가진 블록 하나다. 빈 줄로 나뉜 문단 안에서 글머리로 시작하는 줄은 새 블록을 열고,
    그 밖의 줄은 줄바꿈으로 잘린 것으로 보고 앞 줄에 잇는다. 그림 자리 표시는 버린다.
    """
    blocks: list[MarkdownBlock] = []
    for page, text in pages:
        for paragraph in re.split(r"\n\s*\n", text):
            current: list[str] = []
            kind: BlockKind = "paragraph"
            for raw in paragraph.splitlines():
                line = raw.strip()
                if not line or line == _IMAGE:
                    continue
                if line.startswith("|"):
                    # 표는 줄마다 한 블록. 칸은 ' | '로 잇고 구분선 줄은 버린다
                    _close(blocks, current, page, kind)
                    kind = "paragraph"
                    if not _TABLE_RULE.match(line):
                        cells = [_plain(cell) for cell in line.strip().strip("|").split("|")]
                        row = " | ".join(cell for cell in cells if cell)
                        if row:
                            blocks.append(MarkdownBlock(row, page, None, "table_row"))
                    continue
                heading = _HEADING.match(line)
                if heading:
                    _close(blocks, current, page, kind)
                    kind = "paragraph"
                    title = _plain(heading.group(2))
                    if title:
                        blocks.append(MarkdownBlock(title, page, len(heading.group(1))))
                    continue
                bullet = _BULLET.match(line)
                if bullet:
                    _close(blocks, current, page, kind)
                    kind = "bullet"
                    line = line[bullet.end() :]
                current.append(_plain(line))
            _close(blocks, current, page, kind)
    return blocks


def _close(blocks: list[MarkdownBlock], current: list[str], page: int, kind: BlockKind) -> None:
    """모은 줄을 한 블록으로 잇고 비운다."""
    joined = " ".join(" ".join(current).split())
    if joined:
        blocks.append(MarkdownBlock(joined, page, None, kind))
    current.clear()


def _plain(text: str) -> str:
    """링크, 굵게 표시, 이스케이프 같은 마크다운 꾸밈을 떼고 공백을 하나로 모은다."""
    text = _LINK.sub(r"\1", text)
    text = _STRONG.sub(r"\2", text)
    text = _ESCAPE.sub(r"\1", text)
    return " ".join(text.split())
