"""모델이 겹쳐 넣거나 따로 떼어 놓은 묶음, 겹친 원본 확인 안내를 정리하는 규칙. 모델 요청은 바꾸지 않는다."""

from typing import Any
from uuid import uuid4

from hiremate_ai.agents.analysis.application.layout_structure import revise_structure
from hiremate_ai.agents.analysis.application.normalize import DocumentPlan, build_segments
from hiremate_ai.contract import DocumentNormalizationRequest, DocumentType, PdfPage

_BODY = "본문 문장이 이어지는 충분히 긴 설명 줄입니다"


def _revise(lines: list[tuple[str, float]], *blocks: dict[str, Any]) -> list[Any]:
    spans = [dict(text=t, x=60, y=100 + 20 * i, endX=60 + 9 * len(t), size=size) for i, (t, size) in enumerate(lines)]
    page = PdfPage.model_validate(
        dict(number=1, text="\n".join(t for t, _ in lines), spans=spans, layout=dict(width=600, height=900))
    )
    request = DocumentNormalizationRequest.model_validate(
        dict(
            companyId=uuid4(),
            recruitmentId=uuid4(),
            applicationId=uuid4(),
            documentId=uuid4(),
            revision=1,
            documentType=DocumentType.RESUME,
            pages=[page],
        )
    )
    plan = DocumentPlan.model_validate({"title": None, "blocks": list(blocks)})
    return _shape(revise_structure(plan, build_segments([page]), request).blocks)


def _shape(blocks: list[Any]) -> list[Any]:
    shaped: list[Any] = []
    for block in blocks:
        if block.type == "section":
            shaped.append((block.title, _shape(block.blocks)))
        elif block.type == "paragraph":
            shaped.append(block.segments)
        elif block.type == "visual_notice":
            shaped.append((block.visual_type, block.pages))
        else:
            shaped.append(block.type)
    return shaped


def _p(*refs: str) -> dict[str, Any]:
    return {"type": "paragraph", "segments": list(refs)}


def _s(title: list[str] | None, *blocks: dict[str, Any]) -> dict[str, Any]:
    return {"type": "section", "title": title, "blocks": list(blocks)}


def _notice(kind: str, page: int) -> dict[str, Any]:
    return {"type": "visual_notice", "pages": [page], "visual_type": kind, "message": "원본을 확인해 주세요."}


def test_untitled_groups_nested_one_inside_the_next_come_out_as_siblings() -> None:
    lines = [(_BODY, 10.0)] * 3
    nested = _s(None, _p("1"), _s(None, _p("2"), _s(None, _p("3"))))
    assert _revise(lines, nested) == [(None, [["1"]]), (None, [["2"]]), (None, [["3"]])]


def test_an_untitled_group_inside_a_titled_section_stays_inside() -> None:
    lines = [("경력", 12.0), (_BODY, 10.0), (_BODY, 10.0)]
    titled = _s(["1"], _p("2"), _s(None, _p("3")))
    assert _revise(lines, titled) == [(["1"], [["2"], (None, [["3"]])])]


def test_an_empty_titled_section_takes_the_untitled_group_right_after_it() -> None:
    lines = [("프로젝트", 12.0), (_BODY, 10.0), (_BODY, 10.0)]
    assert _revise(lines, _s(["1"]), _s(None, _p("2-3"))) == [(["1"], [["2-3"]])]


def test_notices_for_the_same_page_collapse_into_the_first_one_with_the_known_kind() -> None:
    lines = [(_BODY, 10.0), (_BODY, 10.0)]
    shaped = _revise(lines, _p("1"), _notice("unknown", 1), _s(None, _p("2"), _notice("image", 1), _notice("image", 1)))
    assert shaped == [["1"], ("image", [1]), (None, [["2"]])]


def test_a_title_repeated_at_the_start_of_its_first_paragraph_is_not_split_into_a_second_section() -> None:
    lines = [("프로젝트", 11.0), ("상품 상세 전환", 10.0), (_BODY, 9.0), (_BODY, 9.0)]
    assert _revise(lines, _s(["1"], _p("1", "2-4"))) == [(["1"], [["2-4"]])]


def test_a_larger_heading_line_left_before_an_untitled_group_becomes_its_title() -> None:
    lines = [(_BODY, 10.0), ("6. 고찰 및 한계", 12.5), (_BODY, 10.0), (_BODY, 10.0)]
    assert _revise(lines, _s(None, _p("1"), _p("2")), _s(None, _p("3-4"))) == [
        (None, [["1"]]),
        (["2"], [["3-4"]]),
    ]
    # 가장 큰 줄("이력서")은 문서 제목으로 빠진다.
    between = [("이력서", 20.0), (_BODY, 10.0), ("경력사항", 14.0), (_BODY, 10.0), (_BODY, 10.0)]
    shaped = _revise(between, _p("1"), _p("2"), _p("3"), _s(None, _p("4-5")))
    assert shaped == [["2"], (["3"], [["4-5"]])]


def test_a_body_size_line_before_an_untitled_group_stays_where_it_is() -> None:
    lines = [(_BODY, 10.0), ("다음 내용", 10.0), (_BODY, 10.0), (_BODY, 10.0)]
    shaped = _revise(lines, _s(None, _p("1"), _p("2")), _s(None, _p("3-4")))
    assert shaped == [(None, [["1"], ["2"]]), (None, [["3-4"]])]


def test_a_centred_page_title_much_larger_than_the_text_titles_its_untitled_group() -> None:
    spans = [
        dict(text="경력기술서", x=238, y=67, endX=351, size=18.0),
        dict(text=_BODY, x=43, y=110, endX=500, size=10.0),
        dict(text=_BODY, x=43, y=130, endX=500, size=10.0),
    ]
    page = PdfPage.model_validate(
        dict(number=1, text="\n".join(str(s["text"]) for s in spans), spans=spans, layout=dict(width=600, height=900))
    )
    request = DocumentNormalizationRequest.model_validate(
        dict(
            companyId=uuid4(),
            recruitmentId=uuid4(),
            applicationId=uuid4(),
            documentId=uuid4(),
            revision=1,
            documentType=DocumentType.RESUME,
            pages=[page],
        )
    )
    plan = DocumentPlan.model_validate({"title": None, "blocks": [_s(None, _p("1"), _p("2-3"))]})
    assert _shape(revise_structure(plan, build_segments([page]), request).blocks) == [(["1"], [["2-3"]])]


def test_a_heading_line_the_model_left_out_titles_the_untitled_group_right_after_it() -> None:
    lines = [("프로필", 12.0), (_BODY, 10.5), (_BODY, 10.5), ("경험", 12.0), (_BODY, 10.5), (_BODY, 10.5)]
    shaped = _revise(lines, _s(None, _p("2-3")), _s(None, _p("5-6")))
    assert shaped == [(["1"], [["2-3"]]), (["4"], [["5-6"]])]


def test_a_left_out_line_that_is_not_larger_than_the_group_is_left_for_assembly() -> None:
    lines = [(_BODY, 10.0), ("다음 내용", 10.0), (_BODY, 10.0), (_BODY, 10.0)]
    shaped = _revise(lines, _s(None, _p("1")), _s(None, _p("3-4")))
    assert shaped == [(None, [["1"]]), (None, [["3-4"]])]


def test_a_left_out_heading_does_not_retitle_a_group_that_already_has_a_title() -> None:
    lines = [("경력", 12.0), ("회사명", 11.0), (_BODY, 10.0), (_BODY, 10.0)]
    shaped = _revise(lines, _s(["2"], _p("3-4")))
    assert shaped == [(["2"], [["3-4"]])]


def test_a_left_out_heading_titles_a_group_of_a_single_line() -> None:
    lines = [(_BODY, 10.5), ("교육", 12.0), ("다온시립전문대 경영지원과 2021.03 - 2024.02", 10.5)]
    shaped = _revise(lines, _s(None, _p("1")), _s(None, _p("3")))
    assert shaped == [(None, [["1"]]), (["2"], [["3"]])]


def test_a_small_label_line_over_a_larger_heading_leaves_the_heading_as_the_group_title() -> None:
    lines = [
        ("PROJECT 01 / 2024.05-2024.06", 8.5),
        ("서로 다른 날의 세 컷", 15.0),
        (_BODY, 10.5),
        (_BODY, 10.5),
        ("PROJECT 02 / 2023.09-2023.11", 8.5),
        ("접시 크기와 제공량", 15.0),
        (_BODY, 10.5),
        (_BODY, 10.5),
    ]
    shaped = _revise(lines, _s(None, _p("1-2"), _p("3-4")), _s(None, _p("5-6"), _p("7-8")))
    assert shaped == [(["2"], [["1"], ["3-4"]]), (["6"], [["5"], ["7-8"]])]


def test_a_label_line_over_a_body_size_line_is_not_a_kicker() -> None:
    lines = [("PROJECT 01 / 2024.05-2024.06", 8.5), ("기간 동안 이어진 설명", 10.5), (_BODY, 10.5), (_BODY, 10.5)]
    shaped = _revise(lines, _s(None, _p("1-2"), _p("3-4")))
    assert shaped == [(None, [["1-2"], ["3-4"]])]


def test_a_label_line_the_model_made_the_title_or_its_own_paragraph_gives_way_to_the_heading_below() -> None:
    lines = [
        ("CASE 01 / 접수 동선", 8.5),
        ("수선 접수와 재고 연결", 15.0),
        (_BODY, 10.5),
        (_BODY, 10.5),
        ("CASE 02 / 영수증 확인", 8.5),
        ("마감 직전의 체크 순서", 15.0),
        (_BODY, 10.5),
        (_BODY, 10.5),
    ]
    shaped = _revise(lines, _s(["1"], _p("2"), _p("3-4")), _s(None, _p("5"), _p("6"), _p("7-8")))
    assert shaped == [(["2"], [["1"], ["3-4"]]), (["6"], [["5"], ["7-8"]])]
    # 제목을 첫 문단에 한 번 더 넣은 답도 같다.
    shaped = _revise(lines, _s(["1"], _p("1"), _p("2"), _p("3-4")), _s(None, _p("5"), _p("6"), _p("7-8")))
    assert shaped == [(["2"], [["1"], ["3-4"]]), (["6"], [["5"], ["7-8"]])]


def test_a_heading_wrapped_over_two_lines_under_a_label_line_titles_the_group_whole() -> None:
    lines = [("CASE 01 / FINANCIAL SAFETY", 9.0), ("무서운 제목보다", 21.0), ("다음 행동이 필요했던 글", 21.0)]
    lines += [(_BODY, 10.5), (_BODY, 10.5)]
    assert _revise(lines, _s(None, _p("1-3"), _p("4-5"))) == [(["2", "3"], [["1"], ["4-5"]])]


def test_a_small_section_label_over_a_body_size_entry_is_not_a_kicker() -> None:
    lines = [("EDUCATION", 8.5), ("해솔상업전문학교", 10.5), ("유통관리과", 10.5), ("2021.03 2023.02", 9.0)]
    assert _revise(lines, _s(["1"], _p("2"), _p("3-4"))) == [(["1"], [["2"], ["3-4"]])]


def test_a_left_out_large_figure_is_not_taken_for_a_heading() -> None:
    lines = [("핵심 지표", 13.0), ("19건", 19.0), ("분기 시장조사 총괄", 10.0)]
    lines += [("31곳", 19.0), ("대리점 표본 관리", 10.0)]
    shaped = _revise(lines, _s(["1"], _p("3")), _s(None, _p("5")))
    assert shaped == [(["1"], [["3"]]), (None, [["5"]])]
