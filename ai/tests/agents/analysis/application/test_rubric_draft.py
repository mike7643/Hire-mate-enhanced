from uuid import uuid4

from hiremate_ai.agents.analysis.application.rubric_draft import (
    CONFIRM_MARK,
    RubricDraft,
    _Draft,
    draft_fallback_rules,
    draft_lines,
    fallback_rules,
    is_fallback,
)
from hiremate_ai.agents.analysis.application.types import Criterion, EvaluationRules, Note
from hiremate_ai.contract import CriterionCategory, CriterionType, PostingContent, RubricDraftLine
from hiremate_ai.llm.fake import FakeLlm

POSTING = PostingContent(
    title="매장 운영 담당",
    job_category="유통",
    employment_type="정규직",
    career="경력 무관",
    location="서울",
    intro="",
    duties=["매장 재고 관리", "직원 교육"],
    qualifications=[],
    preferred=[],
    benefits=[],
)


def criterion(criterion_id: str, text: str, *, saved: bool = False) -> Criterion:
    rules = EvaluationRules(met="정해 둔 충족 기준", unmet="정해 둔 미충족 기준") if saved else fallback_rules(text)
    return Criterion(
        criterion_id=criterion_id,
        category=CriterionCategory.PREFERENCE,
        text=text,
        important=False,
        criterion_type=CriterionType.SINGLE,
        evaluation_rules=rules,
    )


async def test_only_unsaved_criteria_get_a_shared_draft() -> None:
    # 직무 이름 · 기술 이름 없이 쓰이는지 매장 운영 공고로 확인한다
    unsaved = criterion("P-01", f"재고 관리/발주 자동화 경험 {uuid4()}")
    saved = criterion("P-02", "고객 응대 경험", saved=True)
    draft = RubricDraft(
        items=[
            _Draft(
                number=1,
                criterion_type="COMPOSITE",
                met="재고 관리와 발주 자동화를 모두 본인이 했다",
                partial="둘 가운데 하나만 본인이 했다",
                unmet="둘 다 하지 않았다고 적혀 있다",
            )
        ]
    )
    llm = FakeLlm(draft)

    first, _ = await draft_fallback_rules(llm, [unsaved, saved], POSTING)
    second, _ = await draft_fallback_rules(llm, [unsaved, saved], POSTING)

    assert first == second
    assert len(llm.calls) == 1  # 같은 공고 문장은 초안을 다시 쓴다
    drafted, kept = first
    assert drafted.criterion_type == CriterionType.COMPOSITE and not is_fallback(drafted)
    assert drafted.evaluation_rules.partial == "둘 가운데 하나만 본인이 했다"
    assert kept == saved


async def test_failed_draft_keeps_the_posting_sentence() -> None:
    unsaved = criterion("P-01", f"매장 운영 경험 {uuid4()}")

    ([result], _) = await draft_fallback_rules(FakeLlm(), [unsaved], POSTING)  # 응답이 없어 초안을 만들지 못한다

    assert result == unsaved


async def test_chosen_interpretation_is_attached_for_the_recruiter_to_confirm() -> None:
    # 분야를 묶은 가운뎃점처럼 공고 문장만으로 정할 수 없는 해석은 담당자 확인으로 알린다
    unsaved = criterion("P-01", f"유통·커머스 도메인 경험 {uuid4()}")
    notice = Note(
        text=f"'{unsaved.text}'에 맞는 평가 기준이 없어 AI가 만든 판정 기준 초안으로 판정했어요.", source="평가 기준"
    )
    other = Note(text="다른 알림", source="공고")
    draft = RubricDraft(
        items=[
            _Draft(
                number=1,
                criterion_type="SINGLE",
                met="유통 또는 커머스 분야에서 매장 운영 업무를 본인이 했다. 다른 직무 경험은 충족 근거가 아니다",
                unmet="두 분야 모두 업무 경험이 없다고 적혀 있다",
                confirm="두 분야 중 한 분야만 있어도 인정할지, 매장 운영 업무로 좁혀도 될지 확인이 필요하다",
            )
        ]
    )

    (drafted,), notes = await draft_fallback_rules(FakeLlm(draft), [unsaved], POSTING, notes=[notice, other])

    assert drafted.criterion_type == CriterionType.SINGLE
    assert notes[0].text == f"{notice.text}{CONFIRM_MARK}{draft.items[0].confirm}"
    assert notes[1] == other


async def test_lines_get_drafts_before_publishing() -> None:
    lines = [
        RubricDraftLine(category=CriterionCategory.QUALIFICATION, text="위생 관리 자격증 보유"),
        RubricDraftLine(category=CriterionCategory.PREFERENCE, text="재고 관리/발주 자동화 경험"),
        RubricDraftLine(category=CriterionCategory.PREFERENCE, text="직원 교육 경험"),
    ]
    llm = FakeLlm(
        RubricDraft(
            items=[
                _Draft(
                    number=1,
                    criterion_type="CONDITION",
                    met=" 자격증을 보유했다고 적혀 있다 ",
                    partial="조건형에는 쓰지 않는 글",
                    unmet="자격증 기록이 없다",
                    confirm="취득 예정은 미충족으로 봤다",
                ),
                _Draft(
                    number=2,
                    criterion_type="COMPOSITE",
                    met="둘 다 본인이 했다",
                    partial="둘 가운데 하나만 했다",
                    unmet="둘 다 기록이 없다",
                ),
                # 충족을 비운 줄은 돌려주지 않는다. 담당자가 직접 쓴다
                _Draft(number=3, criterion_type="SINGLE", met=" ", unmet="기록이 없다"),
            ]
        )
    )

    drafts = await draft_lines(llm, POSTING, lines)

    assert [item.text for item in drafts.items] == ["위생 관리 자격증 보유", "재고 관리/발주 자동화 경험"]
    first, second = drafts.items
    assert (first.criterion_type, first.met, first.partial) == (
        CriterionType.CONDITION,
        "자격증을 보유했다고 적혀 있다",
        None,
    )
    assert first.confirm == "취득 예정은 미충족으로 봤다"
    assert (second.criterion_type, second.partial) == (CriterionType.COMPOSITE, "둘 가운데 하나만 했다")
    assert len(llm.calls) == 1


async def test_blocked_line_is_not_sent_to_the_model() -> None:
    lines = [RubricDraftLine(category=CriterionCategory.QUALIFICATION, text="30세 이하 남성")]
    llm = FakeLlm()

    drafts = await draft_lines(llm, POSTING, lines)

    assert [(item.blocked, item.met, item.unmet) for item in drafts.items] == [(True, "", "")]
    assert llm.calls == []


async def test_indirect_condition_is_blocked_and_counted_machines_get_a_draft() -> None:
    """ "군필자 우대"는 성별을 돌려 말한 조건이라 막고, "서버 50대"는 세는 말이라 기준 초안을 쓴다."""
    lines = [
        RubricDraftLine(category=CriterionCategory.QUALIFICATION, text="서버 50대 이상 운영 경험"),
        RubricDraftLine(category=CriterionCategory.PREFERENCE, text="군필자 우대"),
        RubricDraftLine(category=CriterionCategory.PREFERENCE, text="30대 이하"),
    ]
    llm = FakeLlm(
        RubricDraft(items=[_Draft(number=1, criterion_type="SINGLE", met="운영했다고 적혀 있다", unmet="기록이 없다")])
    )

    drafts = await draft_lines(llm, POSTING, lines)

    assert [(item.text, item.blocked) for item in drafts.items] == [
        ("서버 50대 이상 운영 경험", False),
        ("군필자 우대", True),
        ("30대 이하", True),
    ]
    assert "서버 50대 이상 운영 경험" in llm.calls[0].user
    assert "군필" not in llm.calls[0].user
