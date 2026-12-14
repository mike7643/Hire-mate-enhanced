"""OpenDocKit이 낸 쪽별 마크다운을 파일 읽기 블록(제목 단계 포함)으로 나눈다. 모델은 부르지 않는다."""

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(?:[•\-*]|\d{1,2}[.)])\s+")
_IMAGE = "[Image]"


@dataclass(frozen=True)
class MarkdownBlock:
    text: str
    page: int
    heading: int | None
    """제목 단계(# 개수). 제목이 아니면 None."""


def markdown_blocks(pages: list[tuple[int, str]]) -> list[MarkdownBlock]:
    """(쪽 번호, 그 쪽 마크다운)을 블록으로 나눈다.

    제목 줄은 단계를 가진 블록 하나다. 빈 줄로 나뉜 문단 안에서 글머리로 시작하는 줄은 새 블록을 열고,
    그 밖의 줄은 줄바꿈으로 잘린 것으로 보고 앞 줄에 잇는다. 그림 자리 표시는 버린다.
    """
    blocks: list[MarkdownBlock] = []
    for page, text in pages:
        for paragraph in re.split(r"\n\s*\n", text):
            current: list[str] = []
            for raw in paragraph.splitlines():
                line = raw.strip()
                if not line or line == _IMAGE:
                    continue
                heading = _HEADING.match(line)
                if heading:
                    _close(blocks, current, page)
                    title = " ".join(heading.group(2).split())
                    if title:
                        blocks.append(MarkdownBlock(title, page, len(heading.group(1))))
                    continue
                bullet = _BULLET.match(line)
                if bullet:
                    _close(blocks, current, page)
                    line = line[bullet.end() :]
                current.append(line)
            _close(blocks, current, page)
    return blocks


def _close(blocks: list[MarkdownBlock], current: list[str], page: int) -> None:
    """모은 줄을 한 블록으로 잇고 비운다."""
    joined = " ".join(" ".join(current).split())
    if joined:
        blocks.append(MarkdownBlock(joined, page, None))
    current.clear()
