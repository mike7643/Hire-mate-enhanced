from uuid import uuid4

import pytest

from hiremate_ai.agents.intake.pages import PageBlock, PageRead
from hiremate_ai.agents.intake.transcribe import transcribe_documents
from hiremate_ai.agents.intake.types import DocumentTranscribeRequest, FileType, TranscribeFile
from hiremate_ai.contract import DocumentType


def request(*files: tuple[DocumentType, int]) -> DocumentTranscribeRequest:
    return DocumentTranscribeRequest(
        documents=[
            TranscribeFile(document_id=uuid4(), type=type_, page_count=count, content=b"%PDF-")
            for type_, count in files
        ]
    )


async def test_every_page_is_written_as_the_text_seen_without_figures() -> None:
    seen: list[tuple[int, FileType]] = []

    async def read(content: bytes, number: int, source: str, kind: FileType) -> PageRead:
        seen.append((number, kind))
        blocks = [
            PageBlock("경력", 2),
            PageBlock("결제 서버를 개발했습니다."),
            PageBlock("승인 API", kind="bullet"),
            PageBlock("중복 요청 제거", kind="sub_bullet"),
            PageBlock("응답 시간 | 180ms | 90ms", kind="table_row"),
            PageBlock("A에서 B로 이어지는 흐름도.", figure=True),
        ]
        return PageRead(blocks if number == 1 else [], True)

    data = request((DocumentType.RESUME, 2), (DocumentType.COVER_LETTER, 1), (DocumentType.PORTFOLIO, 1))

    transcript = await transcribe_documents(data, read)

    # 자기소개서는 문단 글이라 이력서와 같은 지시문으로 읽는다
    assert seen == [(1, "RESUME"), (2, "RESUME"), (1, "RESUME"), (1, "PORTFOLIO")]
    assert [document.document_id for document in transcript.documents] == [file.document_id for file in data.documents]
    # 글자가 없는 쪽은 담지 않는다
    (page,) = transcript.documents[0].pages
    assert page.number == 1
    assert page.text == ("경력\n결제 서버를 개발했습니다.\n- 승인 API\n    - 중복 요청 제거\n응답 시간 | 180ms | 90ms")


async def test_a_page_with_only_figures_has_no_text() -> None:
    async def read(content: bytes, number: int, source: str, kind: FileType) -> PageRead:
        return PageRead([PageBlock("증명서를 찍은 사진.", figure=True)], True)

    transcript = await transcribe_documents(request((DocumentType.RESUME, 1)), read)

    assert transcript.documents[0].pages == []


async def test_a_failed_page_fails_the_whole_reading() -> None:
    """빠진 쪽을 알리지 않고 일부만 읽은 글로 판정하게 두지 않는다."""

    async def read(content: bytes, number: int, source: str, kind: FileType) -> PageRead:
        if number == 2:
            raise RuntimeError("model")
        return PageRead([PageBlock("글")], True)

    with pytest.raises(RuntimeError):
        await transcribe_documents(request((DocumentType.RESUME, 2)), read)
