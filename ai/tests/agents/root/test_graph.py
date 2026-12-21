import re
from typing import Any
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from ncs_context import UNIT, FakeNcs
from root_context import extra_row, form_call, make_context, save_sample_profiles, sessions_of
from sqlalchemy.ext.asyncio import AsyncSession

from hiremate_ai.agents.guardrails import BLIND_BLOCKED_REPLY, BLOCKED_REPLY, ORIGIN_BLOCKED_REPLY
from hiremate_ai.agents.root.find import RecheckItem, RecheckResult
from hiremate_ai.agents.root.graph import (
    BUDGET_EXHAUSTED,
    CHECKING,
    NOT_FINISHED,
    NOT_IN_STAGE,
    REVIEWING,
    VALIDATION_FAILED,
    RootThread,
    build_root_graph,
    run_plan,
    stream_plan,
)
from hiremate_ai.agents.root.handlers import DECISION_REPLY, NOT_INTERVIEW, SELECTION_KEPT
from hiremate_ai.agents.root.review import ClaimJudgement, ClaimVerdict
from hiremate_ai.agents.root.toolkit import RootToolkit, keyword_search, profile_toolkit
from hiremate_ai.agents.root.types import (
    ChatContext,
    ChatItem,
    ChatPlan,
    ChatStatus,
    ChatTab,
    EditAction,
    Intent,
)
from hiremate_ai.config import settings
from hiremate_ai.contract import ApplicantDetail, CompanyProfile, PostingContent, StageType
from hiremate_ai.db.profile import ItemAgent, ItemCategory
from hiremate_ai.db.profile_store import NewItem, save_profile
from hiremate_ai.llm.chat import LAST_CALL, LlmOutputError
from hiremate_ai.llm.fake import FakeLlm, LlmCall, ToolCall
from hiremate_ai.ncs_search.cite import NcsQuery

type Applicants = dict[str, ApplicantDetail]


def context_of(applicants: Applicants, company: CompanyProfile, posting: PostingContent, **kwargs: Any) -> ChatContext:
    return make_context(applicants, company, posting, **{"message": "요청", **kwargs})


def thread_of(context: ChatContext) -> RootThread:
    return RootThread(
        id=f"{context.company.company_id}:{context.stage_id}:{uuid4()}",
        company_id=context.company.company_id,
        stage_id=context.stage_id,
    )


def supported(*ids: str) -> ClaimJudgement:
    return ClaimJudgement(verdicts=[ClaimVerdict(id=value, verdict="SUPPORTED") for value in ids])


def analysis_answer(candidate: str | None = "C1", *refs: str) -> ToolCall:
    item = {
        "candidate": candidate,
        "label": "근거",
        "text": "확인할 점이 있어요.",
        "status": "CHECK",
        "refs": list(refs),
    }
    return form_call("answer", conclusion="정리했어요.", items=[item])


async def test_questions_outside_interview_stage_say_so_before_asking_for_people(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="면접 질문 만들어줘")
    llm = FakeLlm(form_call("questions", scope={"sources": ["selected"]}, checks="none"))

    plan = await run_plan(llm, context)

    assert (plan.intent, plan.message) == (Intent.CLARIFY, NOT_INTERVIEW)


async def test_comparison_asked_with_selection_says_selection_is_kept(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants, sample_company, sample_posting, message="둘을 비교하고 나은 사람을 선택에 넣어줘"
    )
    llm = FakeLlm(
        form_call("answer", scope={"names": ["정유민", "김하늘"]}, select_after=True),
        analysis_answer("C1", "E1"),
        supported("I1", "M"),
    )

    plan = await run_plan(llm, context)

    assert plan.intent is Intent.ANSWER and plan.targets == []
    assert plan.message == f"정리했어요. {SELECTION_KEPT}"


async def test_blocked_skips_model(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="30대 남자 찾아줘")
    llm = FakeLlm()

    assert await run_plan(llm, context) == ChatPlan.answer(Intent.BLOCKED, BLOCKED_REPLY)
    assert llm.calls == []


async def test_mention_outside_stage_clarifies(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=[uuid4()])
    llm = FakeLlm()

    plan = await run_plan(llm, context)

    assert plan.message == NOT_IN_STAGE and llm.calls == []


async def test_model_failure_returns_clarification(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    def broken(call: LlmCall) -> ToolCall:
        raise LlmOutputError("모델 출력을 확인하지 못했다")

    context = context_of(sample_applicants, sample_company, sample_posting, message="음")

    assert await run_plan(FakeLlm(broken), context) == ChatPlan.answer(Intent.CLARIFY, NOT_FINISHED)


async def test_repeated_invalid_plan_ends_with_validation_message(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    bad = form_call("edit", action="ADD", scope={})

    plan = await run_plan(FakeLlm(bad, bad), context)

    assert plan == ChatPlan.answer(Intent.CLARIFY, VALIDATION_FAILED)


async def test_budget_exceeded_message(
    monkeypatch: pytest.MonkeyPatch,
    sample_applicants: Applicants,
    sample_company: CompanyProfile,
    sample_posting: PostingContent,
) -> None:
    monkeypatch.setattr(settings, "llm_agent_max_calls", 3)
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    read = ToolCall("stage_overview")
    llm = FakeLlm(form_call("answer", scope={"sources": ["mentions"]}), read, read, read)

    plan = await run_plan(llm, context)

    assert plan.message == BUDGET_EXHAUSTED and plan.items == []


async def test_analysis_leaves_one_call_for_review(
    monkeypatch: pytest.MonkeyPatch,
    sample_applicants: Applicants,
    sample_company: CompanyProfile,
    sample_posting: PostingContent,
) -> None:
    monkeypatch.setattr(settings, "llm_agent_max_calls", 3)
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    item = {"candidate": "C1", "label": "결정", "text": "아직 미결정이에요.", "status": "OK", "refs": ["E1"]}
    llm = FakeLlm(
        form_call("answer", scope={"sources": ["mentions"]}),
        form_call("answer", conclusion="정리했어요.", items=[item]),
        supported("I1", "M"),
    )

    plan = await run_plan(llm, context)

    assert LAST_CALL in llm.calls[1].user
    assert [call.output.__name__ for call in llm.calls] == ["RootPlan", "AnalysisReply", "ClaimJudgement"]
    assert plan.items[0].status == "OK"


async def test_decision_only_guides_the_user_to_the_screen(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="합격 처리해줘")

    plan = await run_plan(FakeLlm(form_call("decision")), context)

    assert plan.message == DECISION_REPLY and plan.targets == [] and plan.edit is None


async def test_homonym_is_asked_back_without_another_model_call(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, extra_rows=[extra_row("정유민")])
    llm = FakeLlm(form_call("edit", action="ADD", scope={"names": ["정유민"]}))

    plan = await run_plan(llm, context)

    assert plan.intent is Intent.CLARIFY and "2명이에요" in plan.message and len(llm.calls) == 1


async def test_edit_path_runs_without_more_calls(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    llm = FakeLlm(form_call("edit", action="ADD", scope={"sources": ["mentions"]}))

    plan = await run_plan(llm, context)

    assert (plan.intent, plan.edit, plan.targets) == (Intent.EDIT, EditAction.ADD, context.mentions)


async def test_common_applicants_of_tabs_are_added_to_current_tab(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    ids = {name: sample_applicants[name].info.application_id for name in sample_applicants}
    tabs = [
        ChatTab(id=uuid4(), name="경력 5년", current=False, application_ids=[ids["김하늘"], ids["정유민"]]),
        ChatTab(id=uuid4(), name="경력 4년", current=False, application_ids=[ids["정유민"], ids["김하늘"]]),
        ChatTab(id=uuid4(), name="연동 설계", current=False, application_ids=[ids["정유민"], ids["서민재"]]),
        ChatTab(id=uuid4(), name="새 탭", current=True, application_ids=[]),
    ]
    context = context_of(
        sample_applicants, sample_company, sample_posting, message="3개 탭에서 공통된 지원자 찾아줘"
    ).model_copy(update={"tabs": tabs})
    llm = FakeLlm(form_call("edit", action="ADD", scope={"tabs": ["T1", "T2", "T3"]}))

    plan = await run_plan(llm, context)

    assert (plan.intent, plan.edit, plan.targets) == (Intent.EDIT, EditAction.ADD, [ids["정유민"]])


async def test_find_path_records_result(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="금융 경험 찾아줘")
    saver, thread = InMemorySaver(), thread_of(context)
    query = {"mode": "replace", "concepts": ["금융 도메인 경험"], "min_score": None}
    recheck = RecheckResult(results=[RecheckItem(candidate_no=1, met=True, sentence_nos=[1])])
    llm = FakeLlm(form_call("find", query=query, scope={}, remove=False), recheck)

    plan = await run_plan(llm, context, saver=saver, thread=thread)

    saved = await saver.aget_tuple({"configurable": {"thread_id": thread.id}})
    assert saved is not None
    assert plan.intent is Intent.FIND and len(plan.targets) == 1
    assert saved.checkpoint["channel_values"]["result"] == [str(plan.targets[0])]


async def test_answer_path_runs_review(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    llm = FakeLlm(
        form_call("answer", scope={"sources": ["mentions"]}), analysis_answer("C1", "E1"), supported("I1", "M")
    )

    plan = await run_plan(llm, context)

    assert [call.output.__name__ for call in llm.calls] == ["RootPlan", "AnalysisReply", "ClaimJudgement"]
    assert plan.intent is Intent.ANSWER and plan.items[0].application_id == context.mentions[0]
    assert plan.sources == ["전형 결과"]


async def test_ncs_answer_shows_the_checked_original_source(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="NCS에서 서버 개발은 어떻게 나와?")
    ncs = FakeNcs()

    def answer_ncs(call: LlmCall) -> ToolCall:
        match = re.search(r"(E\d+) \[근거 확인\] 서버 프로그램을 구현 한다", call.user)
        assert match is not None
        item = {
            "candidate": None,
            "label": "NCS",
            "text": "서버 프로그램 구현을 다뤄요",
            "status": "OK",
            "refs": [match[1]],
        }
        return form_call("answer", conclusion="NCS 자료를 확인했어요.", items=[item])

    llm = FakeLlm(
        form_call("answer", scope={}),
        ToolCall("search_ncs", {"query": "서버 개발"}),
        NcsQuery(tasks=["서버 프로그램을 구현 한다"], units=[UNIT]),
        answer_ncs,
        supported("I1", "M"),
    )
    plan = await run_plan(llm, context, RootToolkit(search=keyword_search, ncs=ncs))

    assert plan.intent is Intent.ANSWER
    assert plan.items[0].text == "서버 프로그램 구현을 다뤄요"
    assert any("NCS" in source and "서버 프로그램을 구현 한다" in source for source in plan.sources)


async def test_questions_with_checks_go_through_analysis(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants, sample_company, sample_posting, stage_type=StageType.INTERVIEW, mentions=["정유민"]
    )
    focus = [{"candidate": "C1", "text": "결제 경험의 본인 역할", "refs": ["E1"]}]
    llm = FakeLlm(
        form_call("questions", scope={"sources": ["mentions"]}, checks="documents", replace=True),
        form_call("questions", message="정리했어요.", focus=focus),
    )

    plan = await run_plan(llm, context)

    # 확인할 점은 사실 주장이 아니라 물어볼 점이라 근거 판정 모델을 부르지 않는다
    assert [call.output.__name__ for call in llm.calls] == ["RootPlan", "AnalysisReply"]
    assert plan.question_targets == context.mentions and plan.question_replace is True
    assert "결제 경험의 본인 역할" in plan.question_focus[context.mentions[0]]


async def test_questions_fall_back_to_plain_generation_when_no_focus_is_left(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants,
        sample_company,
        sample_posting,
        stage_type=StageType.INTERVIEW,
        later_types=[StageType.ASSESSMENT],
        mentions=["정유민"],
    )
    focus = [{"candidate": "C1", "text": "평가 결과가 없어요.", "refs": ["E1"]}]
    llm = FakeLlm(
        form_call("questions", scope={"sources": ["mentions"]}, checks="documents", replace=True),
        form_call("questions", message="정리했어요.", focus=focus),
    )

    plan = await run_plan(llm, context)

    assert plan.intent is Intent.ANSWER and plan.question_targets == context.mentions
    assert plan.question_replace is True and plan.question_focus == {}


async def test_nothing_left_after_review_asks_back(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    unrelated = ClaimJudgement(
        verdicts=[ClaimVerdict(id="I1", verdict="UNRELATED"), ClaimVerdict(id="M", verdict="SUPPORTED")]
    )
    llm = FakeLlm(form_call("answer", scope={"sources": ["mentions"]}), analysis_answer("C1", "E1"), unrelated)

    plan = await run_plan(llm, context)

    assert plan.intent is Intent.CLARIFY and plan.items == []


async def test_stream_finishes_after_verified_items(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    llm = FakeLlm(
        form_call("answer", scope={"sources": ["mentions"]}), analysis_answer("C1", "E1"), supported("I1", "M")
    )

    events = [event async for event in stream_plan(llm, context)]

    names = [name for name, _ in events]
    assert events[0] == ("status", ChatStatus(text=CHECKING))
    assert names[-1] == "done" and names[-2] == "item"
    assert isinstance(events[-2][1], ChatItem)


async def test_graph_records_streamed_steps_and_seconds(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    saver, thread = InMemorySaver(), thread_of(context)
    llm = FakeLlm(
        form_call("answer", scope={"sources": ["mentions"]}), analysis_answer("C1", "E1"), supported("I1", "M")
    )

    await run_plan(llm, context, saver=saver, thread=thread)

    saved = await saver.aget_tuple({"configurable": {"thread_id": thread.id}})
    assert saved is not None
    turn = saved.checkpoint["channel_values"]["turns"][-1]
    # Root 단계는 깊이 0, 그 아래 도구와 근거 검토 결과는 한 칸 들여 남는다
    assert turn["steps"][0] == {"text": CHECKING, "depth": 0}
    assert {"text": "요청에 맞는 답변을 준비하고 있어요", "depth": 0} in turn["steps"]
    assert {"text": REVIEWING, "depth": 0} in turn["steps"]
    assert turn["steps"][-1]["depth"] == 1 and turn["steps"][-1]["text"].startswith("항목 1개 중 근거 확인")
    assert isinstance(turn["seconds"], int)


async def test_checkpoint_has_no_run_channel(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    saver, thread = InMemorySaver(), thread_of(context)
    llm = FakeLlm(
        form_call("answer", scope={"sources": ["mentions"]}), analysis_answer("C1", "E1"), supported("I1", "M")
    )

    await run_plan(llm, context, saver=saver, thread=thread)

    saved = await saver.aget_tuple({"configurable": {"thread_id": thread.id}})
    assert saved is not None
    assert "run" not in saved.checkpoint["channel_values"]
    assert sample_applicants["정유민"].documents[0].text not in str(saved.checkpoint)


def test_graph_draws_every_branch() -> None:
    edges = {(edge.source, edge.target) for edge in build_root_graph(FakeLlm()).get_graph().edges}

    assert {
        ("guard", "plan"),
        ("guard", "record"),
        ("plan", "find"),
        ("plan", "edit"),
        ("plan", "questions"),
        ("plan", "analyze"),
        ("plan", "reply"),
        ("plan", "record"),
        ("analyze", "review"),
        ("analyze", "record"),
        ("review", "record"),
    } <= edges


def test_graph_input_and_output_hide_the_request_values() -> None:
    graph = build_root_graph(FakeLlm())

    assert "run" not in graph.get_input_jsonschema().get("properties", {})
    assert "run" not in graph.get_output_jsonschema().get("properties", {})


async def test_nodes_return_request_values_as_state_updates(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, mentions=["정유민"])
    llm = FakeLlm(form_call("edit", action="ADD", scope={"sources": ["mentions"]}))
    graph = build_root_graph(llm)

    updates = [
        update
        async for update in graph.astream(
            {"plan": None, "kind": "", "mode": None, "steps": []}, context=context, stream_mode="updates"
        )
    ]

    planned = next(update["plan"] for update in updates if "plan" in update)
    assert planned["run"].plan is not None and planned["run"].rows == [context.candidates[0]]


async def test_blind_hiring_blocks_school_search_without_model(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    blind = sample_posting.model_copy(update={"blind": True})
    context = context_of(sample_applicants, sample_company, blind, message="한빛대 출신 찾아줘")
    llm = FakeLlm()

    assert await run_plan(llm, context) == ChatPlan.answer(Intent.BLOCKED, BLIND_BLOCKED_REPLY)
    assert llm.calls == []


async def save_previous_company(
    session: AsyncSession, company: CompanyProfile, applicant: ApplicantDetail, name: str, sentence: str
) -> None:
    """마지막 회사가 아닌 이전 회사를 프로필에 넣는다."""
    await save_profile(
        session,
        company_id=company.company_id,
        recruitment_id=applicant.info.recruitment_id,
        application_id=applicant.info.application_id,
        agent=ItemAgent.INTERVIEW,
        items=[
            NewItem(
                category=ItemCategory.EXPERIENCE,
                content=sentence,
                evidence=sentence,
                source="이력서",
                experience=name,
            )
        ],
        documents=applicant.documents,
    )


async def test_company_origin_passes_from_guard_to_search(
    db_session: AsyncSession,
    sample_applicants: Applicants,
    sample_company: CompanyProfile,
    sample_posting: PostingContent,
) -> None:
    """이전 회사의 "출신"이 첫 검사, 검색 조건 검사, 프로필 검색, 재확인까지 막히지 않고 이어진다."""
    await save_sample_profiles(db_session, sample_company, sample_applicants)
    kim = sample_applicants["김하늘"]
    sentence = next(line.strip() for line in kim.documents[0].text.splitlines() if "새솔은행" in line)
    await save_previous_company(db_session, sample_company, kim, "새솔은행", sentence)
    context = context_of(sample_applicants, sample_company, sample_posting, message="새솔은행 출신 지원자 찾아줘")
    llm = FakeLlm(
        form_call("find", query={"mode": "replace", "concepts": ["새솔은행 출신"], "min_score": None}, scope={}),
        RecheckResult(results=[RecheckItem(candidate_no=1, met=True, sentence_nos=[1])]),
    )

    plan = await run_plan(llm, context, profile_toolkit(sessions_of(db_session)))

    assert (plan.intent, plan.targets) == (Intent.FIND, [kim.info.application_id])
    assert sentence in llm.calls[1].user


@pytest.mark.parametrize("message", ["부산 출신 찾아줘", "네이버 출신 있어?", "부산이나 새솔은행 출신"])
async def test_origin_of_unknown_name_is_blocked_with_a_way_to_ask(
    message: str,
    db_session: AsyncSession,
    sample_applicants: Applicants,
    sample_company: CompanyProfile,
    sample_posting: PostingContent,
) -> None:
    kim = sample_applicants["김하늘"]
    sentence = next(line.strip() for line in kim.documents[0].text.splitlines() if "새솔은행" in line)
    await save_previous_company(db_session, sample_company, kim, "새솔은행", sentence)
    context = context_of(sample_applicants, sample_company, sample_posting, message=message)
    llm = FakeLlm()

    plan = await run_plan(llm, context, profile_toolkit(sessions_of(db_session)))

    assert plan == ChatPlan.answer(Intent.BLOCKED, ORIGIN_BLOCKED_REPLY)
    assert llm.calls == []


async def test_region_origin_in_model_criteria_is_blocked_after_company_request(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    """요청은 회사였어도 모델이 검색 조건에 지역을 넣으면 검색 전에 막는다."""
    context = context_of(sample_applicants, sample_company, sample_posting, message="스타트업 출신 찾아줘")
    llm = FakeLlm(form_call("find", query={"mode": "replace", "concepts": ["부산 출신"], "min_score": None}, scope={}))

    assert await run_plan(llm, context) == ChatPlan.answer(Intent.BLOCKED, ORIGIN_BLOCKED_REPLY)
    assert len(llm.calls) == 1


async def test_age_band_in_model_criteria_is_blocked_before_search(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    """모델이 나이대를 찾기 조건 하나로 따로 적어도 앞 조건을 세는 대상으로 보지 않고 막는다."""
    context = context_of(sample_applicants, sample_company, sample_posting, message="백엔드 30대 개발자 찾아줘")
    query = {"mode": "replace", "concepts": ["Java", "30대"], "min_score": None}
    llm = FakeLlm(form_call("find", query=query, scope={}))

    assert await run_plan(llm, context) == ChatPlan.answer(Intent.BLOCKED, BLOCKED_REPLY)
    assert len(llm.calls) == 1


async def test_counted_machines_in_model_criteria_are_searched(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    message = "서버 50대 이상 운영해 본 사람 찾아줘"
    context = context_of(sample_applicants, sample_company, sample_posting, message=message)
    query = {"mode": "replace", "concepts": ["서버 50대 이상 운영"], "min_score": None}
    llm = FakeLlm(form_call("find", query=query, scope={}), RecheckResult(results=[]))

    assert (await run_plan(llm, context)).intent is not Intent.BLOCKED
    assert len(llm.calls) == 2


async def test_plan_ncs_reaches_chat_plan(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants, sample_company, sample_posting, stage_type=StageType.INTERVIEW, mentions=["정유민"]
    )
    llm = FakeLlm(form_call("questions", scope={"sources": ["mentions"]}, checks="none", ncs="HELPFUL"))

    plan = await run_plan(llm, context)

    assert plan.question_targets == context.mentions and plan.question_ncs == "HELPFUL"


async def test_plan_without_ncs_stays_skip(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants, sample_company, sample_posting, stage_type=StageType.INTERVIEW, mentions=["정유민"]
    )
    llm = FakeLlm(form_call("questions", scope={"sources": ["mentions"]}, checks="none"))

    plan = await run_plan(llm, context)

    assert plan.question_ncs == "SKIP"
