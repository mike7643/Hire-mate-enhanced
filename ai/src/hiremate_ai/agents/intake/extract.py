"""제출 전 파일을 OpenDocKit으로 쪽별 마크다운으로 바꾼다.

변환은 네트워크를 쓰지 않는다. 그림 설명기는 그림을 외부 모델 서비스로 보내므로 넘기지 않는다 (규칙 11).
워커는 신뢰할 수 없는 업로드를 별도 프로세스에서 메모리와 시간을 제한해 바꾸도록 IsolatedConverter를 넘긴다.
"""

from collections.abc import Awaitable, Callable
from typing import Protocol

from opendockit import ConversionResult
from opendockit.models import SectionKind

MarkdownReader = Callable[[bytes], Awaitable[list[tuple[int, str]]]]
"""PDF 원본을 받아 (쪽 번호, 그 쪽 마크다운) 목록을 돌려주는 함수."""


class Converter(Protocol):
    async def convert(self, data: bytes, filename: str | None = None, /) -> ConversionResult: ...


def opendockit_reader(converter: Converter) -> MarkdownReader:
    async def read(content: bytes) -> list[tuple[int, str]]:
        result = await converter.convert(content, "upload.pdf")
        return [(section.index, section.text) for section in result.sections if section.kind == SectionKind.PAGE]

    return read
