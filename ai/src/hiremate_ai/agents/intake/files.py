"""파일에서 다시 찾기: 읽어 둔 쪽별 파일 글에서 지원자가 말한 내용을 찾는다.

낱말이 조금 달라도 찾을 수 있게 모델이 쪽 글에서 고르고, 코드가 그 쪽에 실제로 있는 글인지 확인한다.
칸에 넣는 글은 모델이 옮긴 글이 아니라 쪽 글의 원문이다. 파일 글은 턴의 실행 context로만 받고 저장하지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, Field

from hiremate_ai.agents.intake.slots import compact
from hiremate_ai.agents.intake.types import FILE_LABELS, FileText, FileType
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

FILE_CHARS = 16000
"""모델에게 한 번에 보이는 쪽 글의 상한."""
MAX_HITS = 3
"""한 번에 보이는 찾은 글 수."""
MIN_CHARS = 4
"""찾은 글의 최소 글자 수 (공백 빼고)."""
CONTEXT_CHARS = 200
"""물음에 답할 때 보이는 원문의 상한."""
FILES_STATUS = "파일을 다시 보고 있어요"
FILES_GONE_REPLY = "파일 내용을 다시 볼 수 없어요. 파일을 다시 올려 읽어 주세요."
NOT_FOUND_REPLY = "파일에서 찾지 못했어요. 그림으로 들어간 글자는 읽지 못해요."
FILES_FAILED_REPLY = "파일을 다시 보지 못했어요. 잠시 뒤 다시 말씀해 주세요."


class FileHit(BaseModel):
    page: int = Field(description="쪽 번호 (목록의 번호)")
    text: str = Field(description="찾은 글. 쪽 글에 적힌 그대로")


class FileHits(BaseModel):
    items: list[FileHit] = Field(default_factory=list, max_length=10, description="찾은 글. 없으면 빈 목록")


@dataclass(frozen=True)
class Passage:
    label: str
    """어디서 찾았는지. 예: 포트폴리오 4쪽."""
    text: str
    """쪽 글의 원문 (줄바꿈은 띄어쓰기 하나로)."""
    context: str = ""
    """찾은 글이 걸친 줄과 다음 줄. 물음에 답할 때 보인다 (제목 줄만 골라도 값이 보이게)."""


@dataclass(frozen=True)
class Search:
    passages: list[Passage]
    pages: int
    """모델에게 보인 쪽 수."""
    cut: bool
    """글이 길어 뒤쪽을 보이지 못했다."""


_SYSTEM = f"""너는 지원자가 올린 파일 글에서 찾을 내용에 맞는 부분을 찾는다.
- 쪽마다 번호가 있다. 맞는 부분마다 쪽 번호(page)와 글(text)을 낸다.
- text는 쪽 글에 적힌 그대로 옮긴다. 한 문장이나 한 줄을 옮기고 고치거나 줄이지 않는다.
- 낱말만 겹치는 줄이나 제목 줄보다 찾을 내용에 답하는 줄을 고른다. 기간을 찾으면 날짜가 적힌 줄이다.
- 낱말이 조금 달라도 뜻이 맞으면 찾는다. 많아도 {MAX_HITS}곳까지 낸다.
- 맞는 부분이 없으면 빈 목록을 낸다.

{UNTRUSTED_RULE}"""


async def search(
    llm: StructuredLlmClient,
    texts: list[FileText],
    query: str,
    file: FileType | None,
    status: Callable[[str], None],
) -> Search:
    """file(없으면 모든 파일)의 쪽 글에서 query에 맞는 글을 찾는다. 모델 호출이 실패하면 예외를 그대로 낸다."""
    pages = [
        (f"{FILE_LABELS[text.type]} {page.number}쪽", page.number, page.text)
        for text in texts
        if file is None or text.type == file
        for page in text.pages
        if page.text.strip()
    ]
    shown: list[tuple[str, int, str]] = []
    size = 0
    for label, number, text in pages:
        if size + len(text) > FILE_CHARS:
            if not shown:
                shown.append((label, number, text[:FILE_CHARS]))
            break
        shown.append((label, number, text))
        size += len(text)
    if not shown:
        return Search([], 0, False)
    status(FILES_STATUS)
    numbered = "\n\n".join(f"{index}. {label}\n{text}" for index, (label, _, text) in enumerate(shown, 1))
    result = await llm.structured(
        FileHits, agent="intake.files", system=_SYSTEM, user=f"찾을 내용: {query}\n\n{data_block('files', numbered)}"
    )
    passages: list[Passage] = []
    for hit in result.items:
        passage = _place(shown, hit)
        if passage is None or len(compact(passage.text)) < MIN_CHARS or passage in passages:
            continue
        passages.append(passage)
    return Search(passages[:MAX_HITS], len(shown), len(shown) < len(pages))


def _place(shown: list[tuple[str, int, str]], hit: FileHit) -> Passage | None:
    """찾은 글이 실제로 있는 쪽. 모델이 목록 번호 대신 실제 쪽 번호를 내기도 하므로 목록 번호, 쪽 번호,
    나머지 쪽 순서로 원문을 찾는다."""
    listed = [shown[hit.page - 1]] if 1 <= hit.page <= len(shown) else []
    numbered = [page for page in shown if page[1] == hit.page]
    for label, _, text in [*listed, *numbered, *shown]:
        span = _span(text, hit.text)
        if span is not None:
            start, end = span
            return Passage(label, " ".join(text[start:end].split()), _context(text, start, end))
    return None


def locate(page: str, text: str) -> str | None:
    """page에서 text(공백, 대소문자 무시)가 있는 곳의 원문. 줄바꿈과 겹친 공백은 띄어쓰기 하나로 바꾼다."""
    span = _span(page, text)
    return " ".join(page[span[0] : span[1]].split()) if span is not None else None


def _span(page: str, text: str) -> tuple[int, int] | None:
    """page에서 text(공백, 대소문자 무시)가 있는 자리 (시작, 끝)."""
    kept = [(index, char.lower()) for index, char in enumerate(page) if not char.isspace() and len(char.lower()) == 1]
    flat = "".join(char for _, char in kept)
    small = "".join(char.lower() for char in text if not char.isspace())
    at = flat.find(small) if small else -1
    if at < 0:
        return None
    return kept[at][0], kept[at + len(small) - 1][0] + 1


def _context(page: str, start: int, end: int) -> str:
    """start부터 end까지가 걸친 줄과 그다음 줄."""
    first = page.rfind("\n", 0, start) + 1
    line_end = page.find("\n", end)
    after = len(page) if line_end < 0 else page.find("\n", line_end + 1)
    text = " ".join(page[first : len(page) if after < 0 else after].split())
    return text if len(text) <= CONTEXT_CHARS else text[: CONTEXT_CHARS - 1] + "…"
