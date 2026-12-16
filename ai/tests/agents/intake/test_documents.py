from hiremate_ai.agents.intake.documents import MAX_PAGE_TEXT, page_markdown
from hiremate_ai.agents.intake.pages import BlockKind, PageBlock


def bullet(text: str, kind: BlockKind = "bullet") -> PageBlock:
    return PageBlock(text, kind=kind)


def test_page_keeps_headings_lists_and_the_figure_where_it_was() -> None:
    text = page_markdown(
        [
            PageBlock("알림 중복 제거", 1),
            PageBlock("작업 내용", 2),
            PageBlock("중복 알림이 쌓였습니다."),
            bullet("키 설계"),
            bullet("주문 번호로 키를 만듦", "sub_bullet"),
            bullet("1. 키 확인"),
            PageBlock("서버가 저장소로\n이어지는 흐름도.", figure=True),
            PageBlock("결과입니다."),
        ],
        blind=False,
    )

    assert (
        text
        == """## 알림 중복 제거

### 작업 내용

중복 알림이 쌓였습니다.

- 키 설계
    - 주문 번호로 키를 만듦
1. 키 확인

> **그림 설명**
>
> 서버가 저장소로 이어지는 흐름도.

결과입니다."""
    )


def test_table_rows_become_one_table() -> None:
    rows = [PageBlock("지표 | 전 | 후", kind="table_row"), PageBlock("지연 | 180ms", kind="table_row")]

    assert page_markdown([PageBlock("표"), *rows], blind=False) == (
        "표\n\n| 지표 | 전 | 후 |\n| --- | --- | --- |\n| 지연 | 180ms |  |"
    )


def test_personal_facts_are_left_out() -> None:
    blocks = [
        PageBlock("나이: 29세"),
        PageBlock("주문 API를 만들었습니다."),
        PageBlock("나이는 29세이다.", figure=True),
    ]

    assert page_markdown(blocks, blind=False) == "주문 API를 만들었습니다."


def test_long_page_is_cut_between_blocks() -> None:
    blocks = [PageBlock("가" * 3000) for _ in range(10)]

    text = page_markdown(blocks, blind=False)

    assert len(text) <= MAX_PAGE_TEXT
    assert set(text.split("\n\n")) == {"가" * 3000}
