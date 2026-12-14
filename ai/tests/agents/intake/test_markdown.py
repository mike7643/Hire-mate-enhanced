from hiremate_ai.agents.intake.markdown import MarkdownBlock, markdown_blocks


def test_headings_keep_their_level() -> None:
    blocks = markdown_blocks([(1, "# 별빛\n\n### Project - 1\n\n## 성능 개선 캐시 도입")])

    assert blocks == [
        MarkdownBlock("별빛", 1, 1),
        MarkdownBlock("Project - 1", 1, 3),
        MarkdownBlock("성능 개선 캐시 도입", 1, 2),
    ]


def test_wrapped_lines_join_and_bullets_split() -> None:
    page = "결과\n\n속도 개선: 조회를\n200ms로 줄임\n\n• 첫째\n• 둘째\n이어짐\n\n1. 번호   항목\n- 줄표 항목"

    assert [(block.text, block.heading) for block in markdown_blocks([(1, page)])] == [
        ("결과", None),
        ("속도 개선: 조회를 200ms로 줄임", None),
        ("첫째", None),
        ("둘째 이어짐", None),
        ("번호 항목", None),
        ("줄표 항목", None),
    ]


def test_image_placeholders_and_pages() -> None:
    blocks = markdown_blocks([(1, "[Image]\n\n가"), (2, "나\n\n[Image]")])

    assert [(block.text, block.page) for block in blocks] == [("가", 1), ("나", 2)]


def test_inline_markup_and_tables_become_plain_text() -> None:
    page = (
        "## **결제 서버** 개선\n\n[저장소](https://example.com) 링크 \\#1\n\n"
        "| 회사 | 기간 |\n| --- | :---: |\n| 가나 | 2021.03 |"
    )

    assert [(block.text, block.heading) for block in markdown_blocks([(1, page)])] == [
        ("결제 서버 개선", 2),
        ("저장소 링크 #1", None),
        ("회사 | 기간", None),
        ("가나 | 2021.03", None),
    ]
