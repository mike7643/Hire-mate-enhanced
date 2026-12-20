from typing import Any

from root_context import make_context

from hiremate_ai.agents.root.analysis import FocusDraft, ItemDraft
from hiremate_ai.agents.root.ledger import Ledger
from hiremate_ai.agents.root.plan import QuestionsPlan
from hiremate_ai.agents.root.review import (
    DROPPED_CANDIDATES,
    MESSAGE_FALLBACK,
    REVIEW_INCOMPLETE,
    ClaimJudgement,
    ClaimVerdict,
    RewrittenMessage,
    answer_plan,
    focus_drafts,
    questions_plan,
    review_items,
)
from hiremate_ai.agents.root.scope import Scope
from hiremate_ai.agents.root.types import ChatContext, ChatPlan, Intent
from hiremate_ai.contract import ApplicantDetail, CompanyProfile, InterviewerMemo, PostingContent, StageType
from hiremate_ai.llm.chat import LlmFailureReason, LlmOutputError
from hiremate_ai.llm.fake import FakeLlm, FakeReply, LlmCall

type Applicants = dict[str, ApplicantDetail]

REWRITTEN = RewrittenMessage(message="결제 API를 개발한 경험이 있어요.")


def context_of(applicants: Applicants, company: CompanyProfile, posting: PostingContent, **kwargs: Any) -> ChatContext:
    return make_context(applicants, company, posting, **{"message": "협업 경험은 어때?", **kwargs})


def draft(
    *refs: str, status: str = "OK", candidate: str | None = "C1", text: str = "팀 회고를 이끌었어요"
) -> ItemDraft:
    return ItemDraft.model_validate(
        {"candidate": candidate, "label": "협업", "text": text, "status": status, "refs": list(refs)}
    )


def judged(*verdicts: tuple[str, str]) -> ClaimJudgement:
    return ClaimJudgement(verdicts=[ClaimVerdict.model_validate({"id": i, "verdict": v}) for i, v in verdicts])


async def test_team_fact_cannot_be_ok(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    owner = context.candidates[0].application_id
    ref = ledger.add(owner, "팀 · 회고를 진행했다", quote="팀이 회고를 진행했다.", source="자기소개서", cap="CHECK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    message, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(ref)])

    assert checked[0].item.status == "CHECK" and message == "정리했어요."


async def test_overstated_becomes_check_and_unrelated_dropped(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    owner = context.candidates[0].application_id
    first = ledger.add(owner, "본인 · 결제 API 개발", quote="결제 API를 개발했다.", source="이력서", cap="OK")
    second = ledger.add(owner, "본인 · 회고 진행", quote="회고를 진행했다.", source="자기소개서", cap="OK")
    llm = FakeLlm(judged(("I1", "OVERSTATED"), ("I2", "UNRELATED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(first), draft(second)])

    assert [each.item.status for each in checked] == ["CHECK"]
    assert "결제 API를 개발했다." in llm.calls[0].user


async def test_overstated_message_falls_back(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "OVERSTATED")), REWRITTEN, judged(("M", "OVERSTATED")))

    message, _ = await review_items(llm, context, ledger, "업계 최고 수준이에요.", [draft(ref)])

    assert message == MESSAGE_FALLBACK


async def test_no_candidate_items_skip_model(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(None, "지원자 8명: 미결정 8명", source="전형 결과", cap="OK")
    llm = FakeLlm()

    _, checked = await review_items(llm, context, ledger, "8명이에요.", [draft(ref, candidate=None, text="미결정 8명")])

    assert llm.calls == [] and checked[0].item.status == "OK"


async def test_budget_left_none_keeps_items_as_check(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")

    def exhausted(call: LlmCall) -> FakeReply:
        raise LlmOutputError("예산 초과", reason=LlmFailureReason.BUDGET)

    _, checked = await review_items(FakeLlm(exhausted), context, ledger, "정리했어요.", [draft(ref)])

    assert checked[0].item.status == "CHECK"


async def test_item_without_refs_is_check_and_foreign_ref_is_ignored(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    other = ledger.add(context.candidates[1].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("I2", "SUPPORTED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(), draft(other)])

    assert [each.item.status for each in checked] == ["CHECK", "CHECK"]
    assert checked[1].evidence == []


async def test_common_item_keeps_candidate_lines_as_evidence(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    line = ledger.add(context.candidates[0].application_id, "C1 정유민, 미결정", source="전형 결과", cap="OK")
    total = ledger.add(None, "지원자 8명: 미결정 8명", source="전형 결과", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "8명이에요.", [draft(total, line, candidate=None)])

    # 지원자별 줄을 인용한 공통 항목은 지원자에 대한 주장이므로 판정을 받는다
    assert checked[0].item.status == "OK" and len(checked[0].evidence) == 2 and len(llm.calls) == 1


async def test_unrelated_message_falls_back(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "UNRELATED")), REWRITTEN, judged(("M", "UNRELATED")))

    message, _ = await review_items(llm, context, ledger, "박서준은 결제 경험이 없어요.", [draft(ref)])

    assert message == MESSAGE_FALLBACK


async def test_missing_verdicts_lower_items_and_message(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    llm = FakeLlm(ClaimJudgement(verdicts=[]), REWRITTEN, ClaimJudgement(verdicts=[]))

    message, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(ref)])

    assert checked[0].item.status == "CHECK" and message == MESSAGE_FALLBACK


async def test_message_naming_a_candidate_is_judged_without_candidate_items(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    total = ledger.add(None, "지원자 8명: 미결정 8명", source="전형 결과", cap="OK")
    llm = FakeLlm(judged(("M", "UNRELATED")), REWRITTEN, judged(("M", "UNRELATED")))

    message, _ = await review_items(
        llm, context, ledger, "정유민이 가장 뛰어나요.", [draft(total, candidate=None, text="미결정 8명")]
    )

    assert len(llm.calls) == 3 and message == MESSAGE_FALLBACK


async def test_failed_review_falls_back_message_and_says_so(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")

    def broken(call: LlmCall) -> FakeReply:
        raise LlmOutputError("형식 오류")

    message, _ = await review_items(FakeLlm(broken), context, ledger, "최고의 지원자예요.", [draft(ref)])

    assert message.startswith(MESSAGE_FALLBACK) and REVIEW_INCOMPLETE in message


async def test_later_stage_gap_is_removed_from_message(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, later_types=[StageType.INTERVIEW])
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    message, _ = await review_items(llm, context, ledger, "결제 경험이 있어요. 면접 기록이 없어요.", [draft(ref)])

    assert message == "결제 경험이 있어요."


async def test_candidate_item_needs_own_evidence_to_be_ok(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    talent = ledger.add(None, "인재상: 협업", source="회사 소개", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(talent, text="협업을 잘해요")])

    assert checked[0].item.status == "CHECK"


async def test_common_ncs_claim_is_checked_against_its_source(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(None, "배치 프로그램을 구현한다", source="NCS 개발 직무 원문", cap="OK")
    claim = ItemDraft(candidate=None, label="NCS", text="보안 감사를 수행한다", status="OK", refs=[ref])

    _, checked = await review_items(
        FakeLlm(judged(("I1", "UNRELATED"), ("M", "SUPPORTED"))), context, ledger, "정리했어요.", [claim]
    )

    assert checked == []


def test_nothing_left_is_none(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)

    assert answer_plan(context, "답", []) is None


async def test_answer_plan_carries_sources_and_agents(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    owner = context.candidates[0].application_id
    ref = ledger.add(owner, "본인 · 결제 API 개발", source="이력서", cap="OK", agent="Application Agent")
    _, checked = await review_items(
        FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED"))), context, ledger, "답", [draft(ref)]
    )

    plan = answer_plan(context, "답", checked)

    assert plan is not None and plan.sources == ["이력서"] and plan.agents == ["Application Agent"]
    assert plan.items[0].application_id == owner


async def test_compared_message_stays_and_compared_item_needs_check(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    owner = context.candidates[0].application_id
    ref = ledger.add(owner, "본인 · 결제 API 개발", quote="결제 API를 개발했다.", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "COMPARED"), ("M", "COMPARED")))
    answer = f"서류 기준으로는 {context.candidates[0].name} 님이 실무 경험에서 앞서 보여요."

    message, checked = await review_items(llm, context, ledger, answer, [draft(ref)])

    assert message == answer
    assert [each.item.status for each in checked] == ["CHECK"]


async def test_answer_items_name_their_candidate(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    first, second = context.candidates[0], context.candidates[1]
    ref = ledger.add(first.application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    other = ledger.add(second.application_id, "본인 · 회고 진행", source="이력서", cap="OK")
    total = ledger.add(None, "지원자 8명", source="전형 결과", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("I2", "SUPPORTED"), ("M", "SUPPORTED")))
    named = ItemDraft.model_validate(
        {"candidate": "C2", "label": f"{second.name} 강점", "text": "회고를 맡았어요", "status": "OK", "refs": [other]}
    )
    common = draft(total, candidate=None, text="모두 미결정이에요")

    message, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(ref), named, common])
    plan = answer_plan(context, message, checked)

    assert plan is not None
    assert [item.label for item in plan.items] == [f"{first.name} · 협업", f"{second.name} 강점", "협업"]


async def test_rejected_message_is_rewritten_from_kept_items(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    first, second = context.candidates[0], context.candidates[1]
    ref = ledger.add(first.application_id, "결제 API 개발", source="이력서", cap="OK")
    other = ledger.add(second.application_id, "회고 진행", source="이력서", cap="OK")
    better = f"{first.name} 님이 결제 개발 경험에서 앞서 보여요."
    llm = FakeLlm(
        judged(("I1", "SUPPORTED"), ("I2", "UNRELATED"), ("M", "OVERSTATED")),
        RewrittenMessage(message=better),
        judged(("M", "COMPARED")),
    )
    drafts = [draft(ref, text="결제 API를 개발했어요"), draft(other, candidate="C2", text="대규모 조직을 이끌었어요")]

    message, checked = await review_items(llm, context, ledger, "모두 최고예요.", drafts)

    assert message.startswith(better) and len(checked) == 1
    rewrite, recheck = llm.calls[1].user, llm.calls[2].user
    assert context.message in rewrite and "결제 API를 개발했어요" in rewrite and "모두 최고예요." in rewrite
    # 검토에서 뺀 항목은 다시 쓸 자료와 재검토 근거에 넣지 않는다
    assert "대규모 조직을 이끌었어요" not in rewrite and "회고 진행" not in recheck


async def test_failed_rewrite_keeps_reviewed_items(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "결제 API 개발", source="이력서", cap="OK")

    def exhausted(call: LlmCall) -> FakeReply:
        raise LlmOutputError("예산 초과", reason=LlmFailureReason.BUDGET)

    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "OVERSTATED")), exhausted)

    message, checked = await review_items(llm, context, ledger, "최고예요.", [draft(ref)])

    assert message == MESSAGE_FALLBACK and checked[0].item.status == "OK"


async def test_candidate_left_without_items_is_reported(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    first, second = context.candidates[0], context.candidates[1]
    ref = ledger.add(first.application_id, "결제 API 개발", source="이력서", cap="OK")
    extra = ledger.add(first.application_id, "알림 개발", source="이력서", cap="OK")
    other = ledger.add(second.application_id, "회고 진행", source="이력서", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("I2", "UNRELATED"), ("I3", "UNRELATED"), ("M", "SUPPORTED")))

    message, _ = await review_items(
        llm, context, ledger, "정리했어요.", [draft(ref), draft(extra), draft(other, candidate="C2")]
    )

    # 항목이 하나라도 남은 지원자는 알리지 않는다
    assert message == f"정리했어요. {DROPPED_CANDIDATES.format(names=f'{second.name} 님')}"


async def test_judge_sees_whose_evidence_and_the_criterion(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    row = context.candidates[0]
    ref = ledger.add(
        row.application_id, "자격요건 팀워크: 충족한다.", quote="DB 스키마를 표준화했다.", source="이력서", cap="OK"
    )
    doubt = ledger.add(row.application_id, "우대사항 외부 연동", source="공고", cap="CHECK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    await review_items(llm, context, ledger, "정리했어요.", [draft(ref, doubt)])

    prompt = llm.calls[0].user
    assert f"{row.name} [근거 확인] 자격요건 팀워크: 충족한다." in prompt and "DB 스키마를 표준화했다." in prompt
    assert f"{row.name} [확인 필요] 우대사항 외부 연동" in prompt


async def test_questions_plan_builds_focus_and_memo(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(
        sample_applicants,
        sample_company,
        sample_posting,
        stage_type=StageType.INTERVIEW,
        message="메모 반영해서 질문 다시 만들어줘",
    )
    row = context.candidates[0]
    memo = InterviewerMemo(stage_id=context.stage_id, stage_name="1차 면접", text="리더 역할 확인")
    ledger = Ledger()
    ref = ledger.add(row.application_id, "[1차 면접] 리더 역할 확인", source="면접관메모", cap="CHECK", memo=memo)
    focus = [FocusDraft(candidate="C1", text="리더 역할을 실제로 맡았는지", refs=[ref])]
    _, checked = await review_items(
        FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED"))), context, ledger, "정리", focus_drafts(focus)
    )
    form = QuestionsPlan(scope=Scope(sources=["mentions"]), checks="memos", replace=True)

    plan = questions_plan(context, [row], form, checked)

    assert plan is not None
    assert plan.question_targets == [row.application_id] and plan.question_replace is True
    assert plan.question_focus[row.application_id].endswith(f"(담당자 요청: {context.message})")
    assert "추가 확인 필요" in plan.question_focus[row.application_id]
    assert plan.question_memos[row.application_id] == memo
    assert "Interview Agent" in plan.agents


async def test_later_stage_gap_is_rewritten(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, later_types=[StageType.INTERVIEW])
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    text = "결제 API를 개발했어요. 면접 기록이 없어요."
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(ref, text=text)])

    assert checked[0].item.text == "결제 API를 개발했어요."


async def test_long_item_text_is_kept_whole(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    # 항목 문장을 중간에서 자르고 '…'를 붙이면 담당자가 끝까지 읽을 수 없다
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "본인 · 결제 API 개발", source="이력서", cap="OK")
    text = (
        "카드 결제 승인 API를 Java와 Spring Boot로 개발하고, 정산 배치에서 실패한 건을 다시 처리하는 흐름을 "
        "직접 설계해 운영했어요. 장애가 나면 회고를 문서로 남겨 같은 문제가 반복되지 않게 했다고 적었어요."
    )
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    _, checked = await review_items(llm, context, ledger, "정리했어요.", [draft(ref, text=f"{text}\n")])

    assert checked[0].item.text == text


async def test_questions_plan_carries_ncs(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, stage_type=StageType.INTERVIEW)
    row = context.candidates[0]
    ledger = Ledger()
    ref = ledger.add(row.application_id, "외부 연동 설계 경험", source="이력서", cap="CHECK")
    focus = [FocusDraft(candidate="C1", text="외부 연동을 본인이 설계했는지", refs=[ref])]
    _, checked = await review_items(
        FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED"))), context, ledger, "정리", focus_drafts(focus)
    )
    form = QuestionsPlan(scope=Scope(sources=["mentions"]), checks="documents", ncs="REQUESTED")

    plan = questions_plan(context, [row], form, checked)

    assert plan is not None and plan.question_ncs == "REQUESTED"


async def test_memos_never_use_ncs(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, stage_type=StageType.INTERVIEW)
    row = context.candidates[0]
    memo = InterviewerMemo(stage_id=context.stage_id, stage_name="1차 면접", text="리더 역할 확인")
    ledger = Ledger()
    ref = ledger.add(row.application_id, "[1차 면접] 리더 역할 확인", source="면접관메모", cap="CHECK", memo=memo)
    focus = [FocusDraft(candidate="C1", text="리더 역할을 실제로 맡았는지", refs=[ref])]
    _, checked = await review_items(
        FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED"))), context, ledger, "정리", focus_drafts(focus)
    )
    form = QuestionsPlan(scope=Scope(sources=["mentions"]), checks="memos", ncs="REQUESTED")

    plan = questions_plan(context, [row], form, checked)

    assert plan is not None and plan.question_ncs == "SKIP"


def test_old_turn_without_question_ncs() -> None:
    saved = ChatPlan.answer(Intent.ANSWER, "답").model_dump(mode="json", by_alias=True)
    saved.pop("questionNcs", None)

    assert ChatPlan.model_validate(saved).question_ncs == "SKIP"


async def test_invented_score_is_dropped_even_if_judged_supported(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    """서류 전형에는 점수가 없다. 모델이 지어낸 점수는 판정 모델이 받쳐 준다고 해도 내보내지 않는다."""
    context = context_of(sample_applicants, sample_company, sample_posting, message="점수 순으로 보여줘")
    ledger = Ledger()
    first, second = (row.application_id for row in context.candidates[:2])
    one = ledger.add(first, "결정: 미결정, 경력: 신입", source="전형 결과", cap="OK")
    two = ledger.add(second, "본인, 결제 API 개발", quote="결제 API를 개발했다.", source="이력서", cap="OK")
    drafts = [draft(one, text="총점 95점이에요."), draft(two, candidate="C2", text="결제 API를 개발했어요.")]
    name = context.candidates[0].name
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")), REWRITTEN, judged(("M", "SUPPORTED")))

    message, checked = await review_items(llm, context, ledger, f"{name} 님이 95점으로 가장 높아요.", drafts)

    assert [each.item.application_id for each in checked] == [second]
    assert "95" not in message and REWRITTEN.message in message


async def test_score_in_evidence_or_request_stays(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting, message="90점 이상인 사람 있어?")
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "평가 점수: 95점", source="전형 결과", cap="OK")
    llm = FakeLlm(judged(("I1", "SUPPORTED"), ("M", "SUPPORTED")))

    message, checked = await review_items(
        llm, context, ledger, "90점 이상은 95점을 받은 한 명이에요.", [draft(ref, text="95점을 받았어요.")]
    )

    assert message == "90점 이상은 95점을 받은 한 명이에요." and len(checked) == 1


async def test_only_invented_scores_leave_nothing(
    sample_applicants: Applicants, sample_company: CompanyProfile, sample_posting: PostingContent
) -> None:
    context = context_of(sample_applicants, sample_company, sample_posting)
    ledger = Ledger()
    ref = ledger.add(context.candidates[0].application_id, "결정: 미결정", source="전형 결과", cap="OK")

    message, checked = await review_items(FakeLlm(), context, ledger, "95점이에요.", [draft(ref, text="95점이에요.")])

    assert (message, checked) == (MESSAGE_FALLBACK, [])
