from ncs_context import OTHER_UNIT, UNIT, FakeNcs, task, units
from pydantic import BaseModel

from hiremate_ai.agents.generation.posting.ncs import (
    NCS_NOT_FOUND,
    NCS_REVIEW_FAILED,
    NCS_SOURCES_DROPPED,
    NCS_UNAVAILABLE,
    Cited,
    LineCitation,
    NcsSources,
    SupportReview,
    SupportVerdict,
    cite_lines,
    find_sources,
    keep_supported,
    ncs_sources,
    sources_block,
)
from hiremate_ai.contract import PostingContent
from hiremate_ai.llm.fake import FakeLlm
from hiremate_ai.ncs_search.cite import NcsQuery


class Malformed(BaseModel):
    """모델이 형식에 맞지 않는 답을 냈을 때. FakeLlm이 다른 형식을 받으면 예외를 낸다."""


def query(units: list[str] | None = None) -> NcsQuery:
    return NcsQuery(tasks=["서버 프로그램을 구현 한다"], units=[UNIT] if units is None else units)


async def test_find_sources_drops_unknown_units() -> None:
    ncs = FakeNcs()
    asked = [UNIT, "9999999999_99v9", OTHER_UNIT, UNIT, UNIT, UNIT, UNIT]

    sources, notice = await find_sources(FakeLlm(query(asked)), ncs, "서버 업무 추천해줘", "백엔드 개발")

    assert ncs.searches == [("서버 업무 추천해줘", ["서버 프로그램을 구현 한다"], [UNIT, OTHER_UNIT])]
    assert sources is not None
    assert notice is None


async def test_find_sources_accepts_unit_lines_copied_whole() -> None:
    """모델이 능력단위 목록의 줄을 통째로 적어도 앞의 코드로 고른다 (실제 모델 평가에서 본 답)."""
    ncs = FakeNcs()
    whole = f"{UNIT} 서버프로그램 구현: 서버 프로그램 구현하기"

    await find_sources(FakeLlm(query([whole])), ncs, "서버 업무 추천해줘", "백엔드 개발")

    assert ncs.searches[0][2] == [UNIT]


async def test_find_sources_gives_unit_list_and_request_to_model() -> None:
    llm = FakeLlm(query())

    await find_sources(llm, FakeNcs(), "서버 업무 추천해줘", "백엔드 개발")

    user = llm.calls[0].user
    assert f"{UNIT} 서버프로그램 구현: 서버 프로그램 구현하기" in user
    assert "## 응용SW엔지니어링" in user
    assert user.index("<data") < user.index("HR 요청: 서버 업무 추천해줘")
    assert "직무: 백엔드 개발" in user


async def test_find_sources_without_units_skips_model() -> None:
    llm = FakeLlm()

    sources, notice = await find_sources(llm, FakeNcs(unit_list=[]), "서버 업무", "백엔드")

    assert (sources, notice) == (None, NCS_NOT_FOUND)
    assert llm.calls == []


async def test_find_sources_unavailable() -> None:
    assert await find_sources(FakeLlm(query()), FakeNcs(unavailable=True), "서버 업무", "백엔드") == (
        None,
        NCS_UNAVAILABLE,
    )


async def test_find_sources_query_failure_is_unavailable() -> None:
    ncs = FakeNcs()

    result = await find_sources(FakeLlm(Malformed()), ncs, "서버 업무", "백엔드")

    assert result == (None, NCS_UNAVAILABLE)
    assert ncs.searches == []


async def test_find_sources_no_results() -> None:
    assert await find_sources(FakeLlm(query()), FakeNcs(found=[]), "서버 업무", "백엔드") == (None, NCS_NOT_FOUND)


async def test_sources_are_numbered_in_search_order() -> None:
    found = [task("a", ["가 한다", "나 한다"]), task("b", ["다 한다", "라 한다"])]

    sources, _ = await find_sources(FakeLlm(query()), FakeNcs(found=found), "서버 업무", "백엔드")

    assert sources is not None
    assert list(sources.items) == ["S1", "S2", "S3", "S4"]
    assert sources.items["S3"] == (found[1], "다 한다")
    assert "[S3] 응용SW엔지니어링 › 서버프로그램 구현 › 서버 프로그램 구현하기: 다 한다" in sources_block(sources)
    assert sources_block(sources).startswith('<data kind="ncs"')


def sources() -> NcsSources:
    return NcsSources(items={"S1": (task(), "서버 프로그램을 구현 한다")})


def content(duties: list[str]) -> PostingContent:
    return PostingContent(
        title="",
        job_category="",
        employment_type="",
        career="",
        location="",
        intro="",
        duties=duties,
        qualifications=[],
        preferred=[],
        benefits=[],
    )


def clean(line: str) -> str:
    return line.removeprefix("- ").strip()


def test_cited_line_matches_cleaned_item() -> None:
    citation = LineCitation(field="주요 업무", line="- 주문 API 개발", sources=["S1"])

    cited = cite_lines([citation], content(["결제 API 개발", "주문 API 개발"]), ["duties"], sources(), clean)

    assert cited == [Cited(label="주요 업무", number=2, line="주문 API 개발", source="S1")]


def test_citation_of_unchanged_field_or_unknown_source_is_dropped() -> None:
    citations = [
        LineCitation(field="자격 요건", line="주문 API 개발", sources=["S1"]),
        LineCitation(field="주요 업무", line="주문 API 개발", sources=["S9"]),
        LineCitation(field="주요 업무", line="없는 줄", sources=["S1"]),
    ]

    assert cite_lines(citations, content(["주문 API 개발"]), ["duties"], sources(), clean) == []


def test_same_citation_is_kept_once() -> None:
    citation = LineCitation(field="주요 업무", line="주문 API 개발", sources=["S1", "S1"])

    cited = cite_lines([citation, citation], content(["주문 API 개발"]), ["duties"], sources(), clean)

    assert len(cited) == 1


def cited(number: int = 1) -> Cited:
    return Cited(label="주요 업무", number=number, line=f"{number}번 업무", source="S1")


async def test_keep_supported_without_citations_skips_model() -> None:
    llm = FakeLlm()

    assert await keep_supported(llm, [], sources(), "백엔드 개발") == ([], None)
    assert llm.calls == []


async def test_keep_supported_keeps_supported() -> None:
    review = SupportReview(verdicts=[SupportVerdict(index=0, verdict="supports")])

    assert await keep_supported(FakeLlm(review), [cited()], sources(), "백엔드 개발") == ([cited()], None)


async def test_keep_supported_drops_unrelated_with_notice() -> None:
    review = SupportReview(
        verdicts=[SupportVerdict(index=0, verdict="supports"), SupportVerdict(index=1, verdict="unrelated")]
    )

    kept, notice = await keep_supported(FakeLlm(review), [cited(1), cited(2)], sources(), "백엔드 개발")

    assert kept == [cited(1)]
    assert notice == NCS_SOURCES_DROPPED


async def test_keep_supported_drops_unjudged() -> None:
    kept, notice = await keep_supported(FakeLlm(SupportReview(verdicts=[])), [cited()], sources(), "백엔드 개발")

    assert (kept, notice) == ([], NCS_SOURCES_DROPPED)


async def test_keep_supported_failure_drops_all() -> None:
    llm = FakeLlm(Malformed())

    assert await keep_supported(llm, [cited()], sources(), "백엔드 개발") == ([], NCS_REVIEW_FAILED)


async def test_keep_supported_shows_line_and_source_to_model() -> None:
    llm = FakeLlm(SupportReview(verdicts=[]))

    await keep_supported(llm, [cited()], sources(), "백엔드 개발")

    assert "1번 업무" in llm.calls[0].user
    assert "서버 프로그램을 구현 한다" in llm.calls[0].user


async def test_keep_supported_shows_job_and_ncs_field_to_model() -> None:
    """원문만 보면 게임 커뮤니티 운영이 사내 동호회 운영과 같아 보여, 공고 직무와 원문의 분야를 함께 준다."""
    llm = FakeLlm(SupportReview(verdicts=[]))

    await keep_supported(llm, [cited()], sources(), "백엔드 개발")

    assert '"job": "백엔드 개발"' in llm.calls[0].user
    assert '"ncs": "응용SW엔지니어링 › 서버프로그램 구현 › 서버 프로그램 구현하기"' in llm.calls[0].user


def test_ncs_sources_keep_first_source_per_line() -> None:
    two = NcsSources(items={"S1": (task(), "서버 프로그램을 구현 한다"), "S2": (task(), "서버 프로그램을 테스트 한다")})
    entries = [
        Cited(label="주요 업무", number=2, line="서버 개발", source="S1"),
        Cited(label="주요 업무", number=2, line="서버 개발", source="S2"),
        Cited(label="우대 사항", number=1, line="테스트 경험", source="S2"),
    ]

    shown = ncs_sources(entries, two)

    assert [(source.field, source.number, source.sentence) for source in shown] == [
        ("duties", 2, "서버 프로그램을 구현 한다"),
        ("preferred", 1, "서버 프로그램을 테스트 한다"),
    ]
    assert shown[0].model_dump() == {
        "field": "duties",
        "number": 2,
        "line": "서버 개발",
        "dutyName": "응용SW엔지니어링",
        "unitCode": UNIT,
        "unitName": "서버프로그램 구현",
        "taskName": "서버 프로그램 구현하기",
        "sentence": "서버 프로그램을 구현 한다",
    }


def test_units_fixture_is_ordered() -> None:
    assert [unit.code for unit in units()] == [UNIT, OTHER_UNIT]
