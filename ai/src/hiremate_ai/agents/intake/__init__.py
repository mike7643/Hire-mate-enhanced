"""지원서 2단계: 제출 전 파일 읽기와 지원자가 AI와 함께 칸을 확인하는 대화.

읽기는 AI 워커 작업(intake/read), 확인 대화는 ai 서버 경로(POST /agents/intake/turn)다.
지원자가 제출하기 전 자료라 저장하지 않고, 모델 호출 로그에도 본문을 남기지 않는다.
"""

from collections.abc import Awaitable, Callable

from hiremate_ai.agents.intake.doubts import find_doubts
from hiremate_ai.agents.intake.extract import MarkdownReader
from hiremate_ai.agents.intake.pages import PageReader
from hiremate_ai.agents.intake.reading import Normalizer, read_files
from hiremate_ai.agents.intake.types import (
    FilePage,
    FileText,
    IntakeReading,
    IntakeReadRequest,
    IntakeSlots,
    ReadDocument,
)
from hiremate_ai.llm.client import StructuredLlmClient


async def read_application_files(
    llm: StructuredLlmClient,
    request: IntakeReadRequest,
    normalize: Normalizer | None = None,
    on_progress: Callable[[IntakeReading], Awaitable[None]] | None = None,
    markdown: MarkdownReader | None = None,
    page_reader: PageReader | None = None,
) -> IntakeReading:
    """올린 이력서로 칸을 채우고, 포트폴리오와 경험기술서는 쪽별 문서로 옮기고, 물어볼 점을 찾는다.

    파일이 여럿이면 한 파일을 다 읽을 때마다 그때까지 채운 칸을 on_progress로 알린다. 물어볼 점은 다 읽은 뒤에 찾는다.
    결과의 texts에는 확인 대화에서 파일을 다시 찾을 쪽별 글만 담는다. PDF에 글이 없는 쪽은 이미지로 읽은 글을
    담고, 그림 설명과 PDF 원본은 담지 않는다.
    """

    async def file_read(documents: list[ReadDocument], slots: IntakeSlots) -> None:
        if on_progress is not None:
            await on_progress(IntakeReading(documents=documents, slots=slots))

    read = await read_files(llm, request, normalize, file_read, markdown, page_reader)
    texts = [
        FileText(
            type=file.type,
            pages=[
                FilePage(number=page.number, text=text)
                for page in file.pages
                if (text := page.text if page.text.strip() else read.scanned.get((file.type, page.number), ""))
            ],
        )
        for file in request.documents
    ]
    return IntakeReading(
        documents=read.documents,
        slots=read.slots,
        doubts=find_doubts(read),
        texts=[text for text in texts if text.pages],
    )


__all__ = ["read_application_files"]
