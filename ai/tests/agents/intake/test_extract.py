from typing import Any

from opendockit import ConversionResult
from opendockit.models import DocumentFormat, Section, SectionKind

from hiremate_ai.agents.intake.extract import opendockit_reader


class FakeConverter:
    def __init__(self, result: ConversionResult) -> None:
        self.result = result
        self.calls: list[tuple[bytes, str | None, dict[str, Any]]] = []

    async def convert(self, data: bytes, filename: str | None = None, **kwargs: Any) -> ConversionResult:
        self.calls.append((data, filename, kwargs))
        return self.result


async def test_reader_returns_page_sections_without_a_describer() -> None:
    converter = FakeConverter(
        ConversionResult(
            format=DocumentFormat.PDF,
            text="",
            sections=[
                Section(kind=SectionKind.PAGE, index=2, text="# 별빛"),
                Section(kind=SectionKind.DOCUMENT, index=1, text="전체"),
            ],
        )
    )

    assert await opendockit_reader(converter)(b"%PDF-") == [(2, "# 별빛")]
    ((data, filename, kwargs),) = converter.calls
    assert (data, filename, kwargs) == (b"%PDF-", "upload.pdf", {})
