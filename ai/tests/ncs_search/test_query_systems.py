"""NCS를 참고하는 Agent마다 능력단위만 고르는 호출에 tasks 지시가 남지 않는지 본다."""

from collections.abc import Awaitable, Callable

import pytest
from ncs_context import UNIT, FakeNcs

from hiremate_ai.agents.generation.interview.ncs import clear_cache, interview_sources
from hiremate_ai.agents.generation.posting.ncs import find_sources as posting_sources
from hiremate_ai.agents.root.analysis import NCS_QUERY_SYSTEM, NCS_TASKS_RULE
from hiremate_ai.contract import PostingContent
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.fake import FakeLlm
from hiremate_ai.ncs_search.cite import NcsTasks, NcsUnits

POSTING = PostingContent(
    title="백엔드 개발자",
    job_category="백엔드 개발자",
    employment_type="정규직",
    career="경력",
    location="서울",
    intro="",
    duties=[],
    qualifications=[],
    preferred=[],
    benefits=[],
)


async def from_posting(llm: LlmClient) -> object:
    return await posting_sources(llm, FakeNcs(full_table=True), "배치 업무를 넣어줘", "백엔드 개발자")


async def from_interview(llm: LlmClient) -> object:
    clear_cache()
    return await interview_sources(llm, FakeNcs(full_table=True), "배치 업무를 물어봐줘", POSTING)


@pytest.mark.parametrize("search", [from_posting, from_interview])
async def test_unit_picking_does_not_ask_for_tasks(search: Callable[[LlmClient], Awaitable[object]]) -> None:
    llm = FakeLlm(NcsTasks(tasks=["배치 프로그램을 개발한다"]), NcsUnits(units=[UNIT]))
    assert await search(llm) is not None
    assert "units에는" in llm.calls[1].system
    assert "tasks" not in llm.calls[1].system


def test_root_can_leave_out_the_tasks_rule() -> None:
    assert NCS_TASKS_RULE in NCS_QUERY_SYSTEM
    assert "tasks" not in NCS_QUERY_SYSTEM.replace(NCS_TASKS_RULE, "")
