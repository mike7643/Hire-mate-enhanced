import base64
import importlib
import io
from typing import Any

import pytest
from PIL import Image

from hiremate_ai.agents.intake import pages
from hiremate_ai.agents.intake.pages import PageBlock, PageItem, PageItems, page_image, page_reader, restore
from hiremate_ai.llm.fake import FakeLlm


def blank_pdf(width: float = 595, height: float = 842) -> bytes:
    pdfium: Any = importlib.import_module("pypdfium2")
    document = pdfium.PdfDocument.new()
    document.new_page(width, height)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


async def fake_image(content: bytes, number: int) -> str:
    return f"data:image/jpeg;base64,{number}"


@pytest.mark.parametrize(("size", "expected"), [((595, 842), (1190, 1684)), ((20000, 10000), (2000, 1000))])
async def test_page_image_is_drawn_within_the_size_limit(size: tuple[float, float], expected: tuple[int, int]) -> None:
    url = await page_image(blank_pdf(*size), 1)

    head, data = url.split(",")
    assert head == "data:image/jpeg;base64"
    assert Image.open(io.BytesIO(base64.b64decode(data))).size == expected


async def test_page_image_fails_on_a_broken_file() -> None:
    with pytest.raises(Exception, match="render"):
        await page_image(b"not a pdf", 1)


async def test_reader_sends_the_page_image_and_keeps_headings_and_figures() -> None:
    llm = FakeLlm(
        PageItems(
            blocks=[
                PageItem(type="title", text="알림 중복 제거"),
                PageItem(type="heading", text="가" * 61),
                PageItem(type="bullet", text="▪"),
                PageItem(type="bullet", text="키 설계"),
                PageItem(type="sub_bullet", text="주문 번호로 만듦"),
                PageItem(type="table_row", text="| 지표 | 전 | 후 |"),
                PageItem(type="figure", text="A에서 B로 이어지는 흐름도."),
            ]
        )
    )

    read = await page_reader(llm, fake_image)(b"%PDF-", 3, "", "PORTFOLIO")

    assert list(llm.calls[0].images) == ["data:image/jpeg;base64,3"]
    assert read.complete
    assert read.blocks == [
        PageBlock("알림 중복 제거", 1),
        PageBlock("가" * 61),
        PageBlock("키 설계", kind="bullet"),
        PageBlock("주문 번호로 만듦", kind="sub_bullet"),
        PageBlock("지표 | 전 | 후", kind="table_row"),
        PageBlock("A에서 B로 이어지는 흐름도.", figure=True),
    ]


async def test_only_page_documents_get_the_block_example() -> None:
    """이력서에 예시를 주면 쪽 글이 몇 블록으로 뭉친다. 이력서에는 주지 않는다."""
    llm = FakeLlm(*(PageItems(blocks=[PageItem(type="paragraph", text="글")]) for _ in range(3)))
    read = page_reader(llm, fake_image)

    await read(b"%PDF-", 1, "", "RESUME")
    await read(b"%PDF-", 1, "", "PORTFOLIO")
    await read(b"%PDF-", 1, "", "EXPERIENCE")

    assert [pages.BLOCK_EXAMPLE in call.system for call in llm.calls] == [False, True, True]


async def test_reader_marks_a_page_that_dropped_most_of_the_text() -> None:
    source = " ".join(f"낱말{number}번" for number in range(pages.MIN_WORDS * 2))
    llm = FakeLlm(PageItems(blocks=[PageItem(type="paragraph", text="낱말0번 낱말1번")]))

    assert not (await page_reader(llm, fake_image)(b"%PDF-", 1, source, "PORTFOLIO")).complete


SOURCE = "요청을 세 단계로 분기하고 Emit 을 호출해\n응답 시간을 180ms에서 90ms로 줄였습니다. R edis 캐시"


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("요청을 세 단계로 분리하고 Emit을 호출해", "요청을 세 단계로 분기하고 Emit을 호출해"),
        ("emit을 호출해 응답 시간을", "Emit을 호출해 응답 시간을"),
        ("응답 시간을 180ms에서 80ms로 줄였습니다.", "응답 시간을 180ms에서 90ms로 줄였습니다."),
        ("Redis 캐시", "Redis 캐시"),
        ("캡처 화면에만 있는 글", "캡처 화면에만 있는 글"),
        ("응답 시간을 크게 줄였습니다.", "응답 시간을 크게 줄였습니다."),
    ],
)
def test_restore_follows_the_text_in_the_pdf(written: str, expected: str) -> None:
    assert restore(written, SOURCE) == expected


def test_restore_keeps_the_text_of_a_scanned_page() -> None:
    assert restore("스캔한 글", "") == "스캔한 글"


RESUME = "경력\n다온커머스 주문플랫폼팀\n2021.03 ~ 2024.02\n새벽물류 인턴\n한빛은행 한빛은형"


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("다운커머스 주문플랫폼팀 2021.03 ~ 2024.02", "다온커머스 주문플랫폼팀 2021.03 ~ 2024.02"),
        ("다운커머스", "다온커머스"),
        ("2021.03 ~ 2024.02 새벽몰류", "2021.03 ~ 2024.02 새벽물류"),
        # 비슷한 원문이 둘이거나 없으면 그대로 둔다
        ("한빛은헹", "한빛은헹"),
        ("캡처 속 이름", "캡처 속 이름"),
    ],
)
def test_names_at_the_edge_or_alone_are_restored(written: str, expected: str) -> None:
    assert restore(written, RESUME) == expected


async def test_table_written_in_one_block_is_split_into_rows() -> None:
    table = "| 지표 | 전 | 후 |\n| --- | --- | --- |\n| 지연 | 180ms | 90ms |"
    llm = FakeLlm(PageItems(blocks=[PageItem(type="table_row", text=table)]))

    read = await page_reader(llm, fake_image)(b"%PDF-", 1, "", "PORTFOLIO")

    assert [block.text for block in read.blocks] == ["지표 | 전 | 후", "지연 | 180ms | 90ms"]
