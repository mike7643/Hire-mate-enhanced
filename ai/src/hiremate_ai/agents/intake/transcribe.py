"""제출한 서류 가운데 PDF에 글자가 없는 것을 쪽 이미지로 다시 읽는다 (워커 작업 application/transcribe).

담당자가 지원자 카드에서 [다시 읽기]를 눌렀을 때 쓴다. 쪽을 읽는 방법은 제출 전 파일 읽기(`pages.py`)와 같고, 칸을
채우거나 물어볼 점을 찾지는 않는다. 서류의 본문이 될 글이라 보이는 글자만 옮기고, 모델이 쓴 그림 설명은 넣지 않는다
(규칙 7).
"""

from collections.abc import Iterable

from hiremate_ai.agents.intake.pages import PageBlock, PageReader
from hiremate_ai.agents.intake.types import (
    DocumentTranscribeRequest,
    DocumentTranscript,
    FilePage,
    FileType,
    TranscriptDocument,
)
from hiremate_ai.contract import DocumentType

_KINDS: dict[DocumentType, FileType] = {DocumentType.PORTFOLIO: "PORTFOLIO", DocumentType.EXPERIENCE: "EXPERIENCE"}
_MARKS = {"bullet": "- ", "sub_bullet": "    - "}


async def transcribe_documents(request: DocumentTranscribeRequest, read: PageReader) -> DocumentTranscript:
    """서류마다 글자가 있는 쪽의 글. 한 쪽이라도 읽지 못하면 예외를 내, 빠진 쪽을 모른 채 판정하지 않게 한다."""
    documents = []
    for file in request.documents:
        pages = []
        for number in range(1, file.page_count + 1):
            seen = await read(file.content, number, "", _KINDS.get(file.type, "RESUME"))
            if text := _text(seen.blocks):
                pages.append(FilePage(number=number, text=text))
        documents.append(TranscriptDocument(document_id=file.document_id, pages=pages))
    return DocumentTranscript(documents=documents)


def _text(blocks: Iterable[PageBlock]) -> str:
    return "\n".join(
        f"{_MARKS.get(block.kind, '') if block.heading is None else ''}{block.text}"
        for block in blocks
        if not block.figure
    )
