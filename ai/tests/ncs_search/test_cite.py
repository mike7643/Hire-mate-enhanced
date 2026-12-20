import asyncio
import re
from typing import Any

import pytest
from ncs_context import OTHER_UNIT, UNIT, FakeNcs, task, units
from pydantic import BaseModel

from hiremate_ai.llm.chat import model_call_budget, reserve_model_calls
from hiremate_ai.llm.fake import FakeLlm
from hiremate_ai.ncs_search.cite import (
    MAX_REWRITES,
    NcsQuery,
    NcsTasks,
    NcsUnits,
    find_sources,
    source_path,
    sources_block,
)
from hiremate_ai.ncs_search.types import NcsUnit

SYSTEM = "면접 확인할 점을 NCS 업무 문장으로 바꾼다."


class Malformed(BaseModel):
    """모델이 형식에 맞지 않는 답을 냈을 때."""


def query(units: list[str] | None = None) -> NcsQuery:
    return NcsQuery(tasks=["배치 프로그램을 구현 한다"], units=[UNIT] if units is None else units)


def picks(*codes: str) -> NcsUnits:
    return NcsUnits(units=list(codes) or [UNIT])


async def test_prefix_numbers_sources() -> None:
    found = [task(sentences=["가 한다", "나 한다"]), task("chunk:2", ["다 한다"])]
    sources, miss = await find_sources(
        FakeLlm(query()), FakeNcs(found=found), "배치 질문", "백엔드", agent="interview", system=SYSTEM, prefix="N"
    )
    assert miss is None
    assert sources is not None
    assert list(sources.items) == ["N1", "N2", "N3"]
    assert sources.items["N3"] == (found[1], "다 한다")


async def test_default_prefix_is_s() -> None:
    sources, _ = await find_sources(FakeLlm(query()), FakeNcs(), "배치", "백엔드", agent="interview", system=SYSTEM)
    assert sources is not None
    assert list(sources.items) == ["S1"]


async def test_uses_given_system_and_agent() -> None:
    llm = FakeLlm(query())
    await find_sources(llm, FakeNcs(), "배치 질문", "백엔드", agent="interview", system=SYSTEM)
    assert llm.calls[0].agent == "interview"
    assert llm.calls[0].system == SYSTEM
    assert "배치 질문" in llm.calls[0].user


async def test_drops_unknown_units() -> None:
    ncs = FakeNcs()
    await find_sources(FakeLlm(query([UNIT, "9999"])), ncs, "배치", "백엔드", agent="interview", system=SYSTEM)
    assert ncs.searches[0][2] == [UNIT]


async def test_unavailable_returns_miss() -> None:
    result = await find_sources(
        FakeLlm(query()), FakeNcs(unavailable=True), "배치", "백엔드", agent="interview", system=SYSTEM
    )
    assert result == (None, "UNAVAILABLE")


async def test_query_failure_is_unavailable() -> None:
    result = await find_sources(FakeLlm(Malformed()), FakeNcs(), "배치", "백엔드", agent="interview", system=SYSTEM)
    assert result == (None, "UNAVAILABLE")


async def test_no_results_returns_not_found() -> None:
    result = await find_sources(FakeLlm(query()), FakeNcs(found=[]), "배치", "백엔드", agent="interview", system=SYSTEM)
    assert result == (None, "NOT_FOUND")


async def test_without_units_skips_model() -> None:
    llm = FakeLlm()
    result = await find_sources(llm, FakeNcs(unit_list=[]), "배치", "백엔드", agent="interview", system=SYSTEM)
    assert result == (None, "NOT_FOUND")
    assert llm.calls == []


async def test_full_table_shortlists_units_by_request_and_rewritten_tasks() -> None:
    """일상 표현('밤마다 도는 일')으로는 맞는 단위가 후보에 없어, 업무 문장으로 바꿔 요청과 함께 찾는다."""
    ncs = FakeNcs(full_table=True)
    llm = FakeLlm(NcsTasks(tasks=["배치 프로그램을 개발한다", "배치 작업을 예약한다"]), picks())
    sources, miss = await find_sources(llm, ncs, "밤마다 도는 일", "백엔드", agent="interview", system=SYSTEM)
    assert miss is None and sources is not None
    assert ncs.shortlists == [("밤마다 도는 일", ["배치 프로그램을 개발한다", "배치 작업을 예약한다"], "백엔드")]
    assert [call.agent for call in llm.calls] == ["interview", "interview"]
    assert "밤마다 도는 일" in llm.calls[0].user and "백엔드" in llm.calls[0].user
    assert UNIT in llm.calls[1].user and "밤마다 도는 일" in llm.calls[1].user


async def test_rewritten_tasks_are_searched_without_writing_them_again() -> None:
    """모델이 쓴 글자 수만큼 다른 요청이 기다린다. 업무 문장은 한 번만 쓰고 두 번째 호출은 단위만 고른다."""
    ncs = FakeNcs(full_table=True)
    llm = FakeLlm(NcsTasks(tasks=["배치 프로그램을 개발한다", "배치 작업을 예약한다"]), picks())
    await find_sources(llm, ncs, "밤마다 도는 일", "백엔드", agent="interview", system=SYSTEM)
    assert [call.output.__name__ for call in llm.calls] == ["NcsTasks", "NcsUnits"]
    assert ncs.searches == [("밤마다 도는 일", ["배치 프로그램을 개발한다", "배치 작업을 예약한다"], [UNIT])]


async def test_tasks_rule_is_left_out_when_only_units_are_picked() -> None:
    """답에 tasks가 없는데 tasks를 쓰라고 하면, 업무가 없는 요청('연봉을 올려 줘')에도 단위를 고른다."""
    rule = "- tasks에는 업무 문장을 쓴다.\n"
    system = f"규칙:\n{rule}- units에는 코드를 쓴다.\n"
    llm = FakeLlm(NcsTasks(tasks=["배치 프로그램을 개발한다"]), picks(), NcsTasks(tasks=[]), query())
    for _ in range(2):
        await find_sources(
            llm, FakeNcs(full_table=True), "배치", "백엔드", agent="interview", system=system, tasks_rule=rule
        )
    assert llm.calls[1].system == "규칙:\n- units에는 코드를 쓴다.\n"
    assert llm.calls[3].system == system


@pytest.mark.parametrize("form", [NcsQuery, NcsUnits])
def test_unit_format_allows_only_the_code(form: type[BaseModel]) -> None:
    """형식을 제한하지 않으면 모델이 '코드 이름: 업무들' 줄을 통째로 옮겨 적어 오래 걸린다.

    판 번호까지 쓰게 하면 끝에 숫자를 하나 더 붙여('20v20') 없는 코드가 된다.
    """
    pattern = form.model_json_schema()["properties"]["units"]["items"]["pattern"]
    assert re.fullmatch(pattern, UNIT.split("_")[0])
    assert not re.search(pattern, UNIT)
    assert not re.search(pattern, f"{UNIT} 서버프로그램 구현")


async def test_rewrites_are_skipped_when_many_are_running(monkeypatch: pytest.MonkeyPatch) -> None:
    """검색이 겹치면 모델 서버가 느려져 모두 시간 한도를 넘는다. 넘치는 검색은 기다리지 않고 요청만으로 찾는다."""
    running = 0
    full = asyncio.Event()

    async def search(ncs: FakeNcs) -> None:
        llm = FakeLlm(NcsTasks(tasks=["배치 프로그램을 개발한다"]), picks())
        answer = llm.structured

        async def wait_for_the_rest(form: Any, **kwargs: Any) -> Any:
            nonlocal running
            if form is NcsTasks:
                running += 1
                await full.wait()
            return await answer(form, **kwargs)

        monkeypatch.setattr(llm, "structured", wait_for_the_rest)
        await find_sources(llm, ncs, "배치", "백엔드", agent="interview", system=SYSTEM)

    rewriting = [FakeNcs(full_table=True) for _ in range(MAX_REWRITES)]
    tasks = [asyncio.create_task(search(ncs)) for ncs in rewriting]
    await asyncio.sleep(0.01)
    assert running == MAX_REWRITES

    extra = FakeNcs(full_table=True)
    async with asyncio.timeout(1):
        sources, miss = await find_sources(FakeLlm(query()), extra, "배치", "백엔드", agent="interview", system=SYSTEM)
    assert miss is None and sources is not None
    assert extra.shortlists == [("배치", [], "백엔드")]

    full.set()
    await asyncio.gather(*tasks)
    assert all(ncs.shortlists[0][1] == ["배치 프로그램을 개발한다"] for ncs in rewriting)
    after = FakeNcs(full_table=True)
    await search(after)
    assert after.shortlists[0][1] == ["배치 프로그램을 개발한다"]


async def test_failed_rewrite_shortlists_by_request() -> None:
    ncs = FakeNcs(full_table=True)
    sources, miss = await find_sources(
        FakeLlm(Malformed(), query()), ncs, "배치", "백엔드", agent="interview", system=SYSTEM
    )
    assert miss is None and sources is not None
    assert ncs.shortlists == [("배치", [], "백엔드")]


async def test_empty_rewrite_shortlists_by_request() -> None:
    ncs = FakeNcs(full_table=True)
    await find_sources(FakeLlm(NcsTasks(tasks=[" "]), query()), ncs, "배치", "백엔드", agent="interview", system=SYSTEM)
    assert ncs.shortlists == [("배치", [], "백엔드")]


async def test_last_model_call_is_kept_for_the_query() -> None:
    """Root가 두 번을 남겨 둔 채 부르고 쓸 호출이 하나뿐이면, 문장 바꾸기를 건너뛰고 검색어 만들기에 쓴다."""
    ncs = FakeNcs(full_table=True)
    llm = FakeLlm(query())
    with model_call_budget(3), reserve_model_calls(2):
        sources, miss = await find_sources(llm, ncs, "배치", "백엔드", agent="root", system=SYSTEM)
    assert miss is None and sources is not None
    assert ncs.shortlists == [("배치", [], "백엔드")]


async def test_strict_units_drop_results_from_other_domains() -> None:
    ncs = FakeNcs(found=[task(unit="2001020212_23v6")])
    result = await find_sources(FakeLlm(query()), ncs, "배치", "백엔드", agent="root", system=SYSTEM, strict_units=True)
    assert result == (None, "NOT_FOUND")


async def test_sources_block_and_path() -> None:
    sources, _ = await find_sources(
        FakeLlm(query()), FakeNcs(), "배치", "백엔드", agent="interview", system=SYSTEM, prefix="N"
    )
    assert sources is not None
    assert source_path(task()) == "응용SW엔지니어링 › 서버프로그램 구현 › 서버 프로그램 구현하기"
    assert sources_block(sources).startswith('<data kind="ncs"')
    line = "[N1] 응용SW엔지니어링 › 서버프로그램 구현 › 서버 프로그램 구현하기: 서버 프로그램을 구현 한다"
    assert line in sources_block(sources)


async def test_accepts_unit_lines_copied_whole() -> None:
    """모델이 능력단위 목록의 줄을 통째로 적어도 앞의 코드로 고른다 (실제 모델 평가에서 본 답)."""
    ncs = FakeNcs()
    whole = f"{UNIT} 서버프로그램 구현: 서버 프로그램 구현하기"
    await find_sources(FakeLlm(query([whole])), ncs, "배치", "백엔드", agent="interview", system=SYSTEM)
    assert ncs.searches[0][2] == [UNIT]


async def test_accepts_code_without_version() -> None:
    """모델이 코드 뒤의 판 번호를 빼고 적어도 고른 단위를 버리지 않는다 (실제 모델 평가에서 본 답)."""
    ncs = FakeNcs()
    bare = UNIT.split("_")[0]
    await find_sources(FakeLlm(query([bare])), ncs, "배치", "백엔드", agent="interview", system=SYSTEM)
    assert ncs.searches[0][2] == [UNIT]


async def test_units_are_listed_under_their_own_duty() -> None:
    """후보는 가까운 순서라 분야가 섞여 온다. 떨어져 나온 같은 분야의 단위도 그 분야 제목 아래에 둔다."""
    first, second = units()
    mixing = NcsUnit(code="0803030101_23v1", name="믹스", duty_name="음악콘텐츠제작", task_names=["믹스하기"])
    llm = FakeLlm(query())
    await find_sources(
        llm, FakeNcs(unit_list=[first, mixing, second]), "배치", "백엔드", agent="interview", system=SYSTEM
    )
    listed = [line for line in llm.calls[0].user.splitlines() if line.startswith("##") or "_23v" in line]
    assert listed == [
        "## 응용SW엔지니어링",
        f"{UNIT} 서버프로그램 구현: 서버 프로그램 구현하기",
        f"{OTHER_UNIT} 인터페이스 구현: 인터페이스 구현하기",
        "## 음악콘텐츠제작",
        "0803030101_23v1 믹스: 믹스하기",
    ]


BATCH, SCREEN, SOUND = "2001020211_23v6", "2001020225_23v6", "0803040607_23v3"


def mixed_units() -> list[NcsUnit]:
    """직무(영상 편집자)와 같은 분야의 단위는 SOUND와 SCREEN이고, 요청에 더 가까운 것은 SOUND다."""
    return [
        NcsUnit(code=BATCH, name="믹스", duty_name="음악콘텐츠제작", task_names=[]),
        NcsUnit(code=SOUND, name="오디오작업", duty_name="영상편집", task_names=[]),
        NcsUnit(code=SCREEN, name="색보정", duty_name="영상편집", task_names=[]),
    ]


async def searched_units(ncs: FakeNcs, picked: list[str], job: str = "영상 편집자") -> list[str]:
    llm = FakeLlm(NcsTasks(tasks=["오디오를 믹싱한다"]), NcsUnits(units=picked))
    await find_sources(llm, ncs, "소리 크기 맞추기", job, agent="interview", system=SYSTEM)
    return ncs.searches[0][2]


async def test_adds_closest_unit_of_the_jobs_own_duty_last() -> None:
    """모델은 이름이 비슷한 다른 산업의 단위를 고르기도 해, 직무가 속한 분야의 가장 가까운 단위를 하나 보탠다."""
    ncs = FakeNcs(unit_list=mixed_units(), full_table=True, job_unit=SCREEN)
    assert await searched_units(ncs, [BATCH]) == [BATCH, SOUND]


async def test_does_not_add_a_unit_already_picked() -> None:
    ncs = FakeNcs(unit_list=mixed_units(), full_table=True, job_unit=SCREEN)
    assert await searched_units(ncs, [SOUND, BATCH]) == [SOUND, BATCH]


async def test_added_unit_stays_within_the_limit() -> None:
    others = [
        NcsUnit(code=f"010101010{n}_23v1", name="다른 일", duty_name="다른 분야", task_names=[]) for n in range(5)
    ]
    ncs = FakeNcs(unit_list=[*others, *mixed_units()], full_table=True, job_unit=SCREEN)
    codes = [unit.code for unit in others]
    assert await searched_units(ncs, codes) == [*codes[:4], SOUND]


async def test_adds_nothing_without_job() -> None:
    ncs = FakeNcs(unit_list=mixed_units(), full_table=True, job_unit=SCREEN)
    assert await searched_units(ncs, [BATCH], job="") == [BATCH]


async def test_adds_nothing_when_model_picks_nothing() -> None:
    """업무가 없는 요청('연봉을 올려 줘')에 억지로 출처를 붙이지 않는다."""
    ncs = FakeNcs(unit_list=mixed_units(), full_table=True, job_unit=SCREEN)
    assert await searched_units(ncs, []) == []


async def test_failed_job_search_keeps_picked_units() -> None:
    ncs = FakeNcs(unit_list=mixed_units(), full_table=True, unavailable=True)
    assert await searched_units(ncs, [BATCH]) == [BATCH]


async def test_finds_the_jobs_duty_while_model_picks(monkeypatch: pytest.MonkeyPatch) -> None:
    """직무 분야 찾기는 모델이 고르는 동안 끝낸다. 검색 시간 한도가 짧아 차례로 기다리지 않는다."""
    started = asyncio.Event()

    class Ncs(FakeNcs):
        async def unit_for_job(self, job: str, units: list[str]) -> str | None:
            started.set()
            return SCREEN

    ncs = Ncs(unit_list=mixed_units(), full_table=True)
    llm = FakeLlm(NcsTasks(tasks=["오디오를 믹싱한다"]), picks(BATCH))
    answer = llm.structured

    async def pick_after_job_search_starts(form: Any, **kwargs: Any) -> Any:
        if form is NcsUnits:
            await asyncio.wait_for(started.wait(), timeout=1)
        return await answer(form, **kwargs)

    monkeypatch.setattr(llm, "structured", pick_after_job_search_starts)
    await find_sources(llm, ncs, "소리 크기 맞추기", "영상 편집자", agent="interview", system=SYSTEM)
    assert ncs.searches[0][2] == [BATCH, SOUND]
