from dataclasses import replace

import pytest
from application_context import TODAY, YUMIN_API, verdict

from hiremate_ai.agents.analysis.application.extract import locate
from hiremate_ai.agents.analysis.application.judge import (
    CriteriaJudgement,
    Evidence,
    RequirementPart,
    apply_verification,
    baseless_number,
    judge_answers,
    recheck_criteria,
)
from hiremate_ai.agents.analysis.application.review import ClaimReview
from hiremate_ai.agents.analysis.application.types import (
    Actor,
    Criterion,
    CriterionResult,
    EvaluationRules,
    Fact,
)
from hiremate_ai.contract import (
    ApplicantDetail,
    CriterionCategory,
    CriterionType,
    Verdict,
)
from hiremate_ai.llm.fake import FakeLlm


@pytest.fixture
def criterion() -> Criterion:
    return Criterion(
        criterion_id="Q-01",
        category=CriterionCategory.QUALIFICATION,
        text="Java API 개발 경험",
        important=False,
        criterion_type=CriterionType.SINGLE,
        evaluation_rules=EvaluationRules(met="직접 구현한 근거가 있다", unmet="구현 근거가 없다"),
    )


@pytest.fixture
def evidence(sample_applicants: dict[str, ApplicantDetail]) -> Evidence:
    applicant = sample_applicants["정유민"]
    return Evidence(applicant.documents, [], [], None, TODAY)


@pytest.mark.parametrize("returned_id", ["Q-01", " Q-01 ", "[Q-01]", "  [ Q-01 ]  "])
def test_display_brackets_match_the_requested_criterion(
    criterion: Criterion,
    evidence: Evidence,
    returned_id: str,
) -> None:
    [result] = judge_answers([criterion], [verdict(returned_id, "MET", YUMIN_API)], evidence)
    assert result.criterion_id == "Q-01"
    assert result.verdict == Verdict.MET
    assert result.quotes and result.quotes[0].sentence in evidence.documents[0].text


@pytest.mark.parametrize("returned_id", ["Q-1", "[Q-99]", "[[Q-01]]", "Q-01 extra", "[P-01]"])
def test_unknown_or_ambiguous_id_is_not_guessed(
    criterion: Criterion,
    evidence: Evidence,
    returned_id: str,
) -> None:
    [result] = judge_answers([criterion], [verdict(returned_id, "MET", YUMIN_API)], evidence)
    assert result.verdict == Verdict.UNKNOWN
    assert "모델 응답에 이 항목이 없어" in result.reason


@pytest.mark.parametrize("reverse", [True, False])
def test_conflicting_duplicate_cannot_be_overwritten(
    criterion: Criterion,
    evidence: Evidence,
    reverse: bool,
) -> None:
    answers = [verdict("[Q-01]", "MET", YUMIN_API), verdict("Q-01", "NOT_MET")]
    if reverse:
        answers.reverse()
    answers.append(verdict("[ Q-01 ]", "MET", YUMIN_API))
    [result] = judge_answers([criterion], answers, evidence)
    assert result.verdict == Verdict.UNKNOWN
    assert "서로 달라" in result.reason


def test_identical_duplicate_is_safe(criterion: Criterion, evidence: Evidence) -> None:
    answer = verdict("Q-01", "MET", YUMIN_API)
    wrapped = answer.model_copy(update={"criterion_id": "[Q-01]"})
    [result] = judge_answers([criterion], [answer, wrapped], evidence)
    assert result.verdict == Verdict.MET


@pytest.mark.parametrize("invalid_evidence", ["", "Redis로 분산 락을 구현해 결제 중복을 막았습니다."])
def test_matching_id_does_not_bypass_evidence_checks(
    criterion: Criterion,
    evidence: Evidence,
    invalid_evidence: str,
) -> None:
    answer = verdict("[Q-01]", "MET", *([invalid_evidence] if invalid_evidence else []))
    [result] = judge_answers([criterion], [answer], evidence)
    assert result.verdict == Verdict.UNKNOWN
    assert "근거 문장" in result.reason


def unknown(criterion: Criterion) -> CriterionResult:
    return CriterionResult(
        criterion_id=criterion.criterion_id,
        category=criterion.category,
        text=criterion.text,
        important=False,
        criterion_type=criterion.criterion_type,
        verdict=Verdict.UNKNOWN,
        reason="본인 역할 확인",
    )


async def test_recheck_uses_the_same_id_rules(criterion: Criterion, evidence: Evidence) -> None:
    llm = FakeLlm(CriteriaJudgement(verdicts=[verdict("[ Q-01 ]", "MET", YUMIN_API)]))

    [result] = await recheck_criteria(llm, [criterion], [unknown(criterion)], evidence)

    assert result.verdict == Verdict.MET and result.recheck_count == 1
    # 앞 판정 이유와 제출 문서 전체를 함께 주고 한 번에 다시 묻는다
    assert "앞 판정 이유: 본인 역할 확인" in llm.calls[0].user and "재확인" in llm.calls[0].user


async def test_recheck_does_not_pick_the_first_conflicting_answer(criterion: Criterion, evidence: Evidence) -> None:
    llm = FakeLlm(CriteriaJudgement(verdicts=[verdict("Q-01", "MET", YUMIN_API), verdict("[Q-01]", "NOT_MET")]))

    [result] = await recheck_criteria(llm, [criterion], [unknown(criterion)], evidence)

    assert result.verdict == Verdict.UNKNOWN and "서로 달라" in result.reason


async def test_recheck_asks_only_unknown_items_once(criterion: Criterion, evidence: Evidence) -> None:
    other = criterion.model_copy(update={"criterion_id": "Q-02", "text": "Spring Boot 경험"})
    settled = unknown(other).model_copy(update={"verdict": Verdict.MET})
    llm = FakeLlm(CriteriaJudgement(verdicts=[verdict("Q-01", "MET", YUMIN_API)]))

    results = await recheck_criteria(llm, [criterion, other], [unknown(criterion), settled], evidence)

    assert [result.verdict for result in results] == [Verdict.MET, Verdict.MET]
    assert results[1] == settled  # 확인 필요가 아닌 항목은 그대로 둔다
    assert len(llm.calls) == 1 and "[Q-02]" not in llm.calls[0].user
    assert await recheck_criteria(FakeLlm(), [other], [settled], evidence) == [
        settled
    ]  # 물을 항목이 없으면 묻지 않는다


YUMIN_LATENCY = "하루 120만 건 승인 트랜잭션을 처리하는 승인 서버의 응답 시간을 180ms에서 90ms로 줄였습니다."


def _fact(evidence: Evidence, sentence: str, actor: Actor) -> Fact:
    quote = locate(sentence, list(evidence.documents))
    assert quote is not None
    return Fact(kind="EXPERIENCE", statement="Java API를 개발했다.", actor=actor, quotes=[quote])


@pytest.mark.parametrize("fact_actor", [Actor.TEAM, Actor.UNCLEAR])
def test_met_is_kept_for_team_fact(
    criterion: Criterion,
    evidence: Evidence,
    fact_actor: Actor,
) -> None:
    # 본인이 했는지는 면접에서 가린다. 서류 판정은 근거가 받쳐 주면 충족 그대로다
    with_fact = replace(evidence, facts=[_fact(evidence, YUMIN_API, fact_actor)])
    answer = verdict("Q-01", "MET", YUMIN_API)
    [result] = judge_answers([criterion], [answer], with_fact)
    assert result.verdict == Verdict.MET
    assert result.role is None


def test_quotes_keep_the_model_order(criterion: Criterion, evidence: Evidence) -> None:
    with_fact = replace(evidence, facts=[_fact(evidence, YUMIN_LATENCY, Actor.SELF)])
    answer = verdict("Q-01", "MET", YUMIN_API, YUMIN_LATENCY)
    [result] = judge_answers([criterion], [answer], with_fact)
    assert [quote.sentence for quote in result.quotes][0] in YUMIN_API


def test_undecided_criterion_is_kept_apart_from_the_applicant(criterion: Criterion, evidence: Evidence) -> None:
    # 기준이 규모를 정하지 않아 판정이 갈리는 점은 지원자 확인할 점이 아니라 평가 설정 검토로 남긴다
    note = "기준에 '대규모'의 규모가 정해져 있지 않음"
    answer = verdict("Q-01", "UNKNOWN", YUMIN_LATENCY).model_copy(update={"setting_note": note, "unknown_parts": []})
    [result] = judge_answers([criterion], [answer], evidence)
    assert result.verdict == Verdict.UNKNOWN
    assert result.setting_note == note


@pytest.mark.parametrize(
    ("criterion_type", "found_second", "expected"),
    [
        # 나열한 것을 모두 요구하므로, 한 부분이라도 확인되지 않으면 충족이 아니다
        (CriterionType.SINGLE, False, Verdict.NOT_MET),
        (CriterionType.COMPOSITE, False, Verdict.PARTIAL),
        (CriterionType.SINGLE, True, Verdict.MET),
    ],
)
def test_every_required_part_must_be_found(
    criterion: Criterion, evidence: Evidence, criterion_type: CriterionType, found_second: bool, expected: Verdict
) -> None:
    listed = criterion.model_copy(update={"text": "A, B 등 활용 경험", "criterion_type": criterion_type})
    parts = [RequirementPart(part="A", found=True), RequirementPart(part="B", found=found_second)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})
    [result] = judge_answers([listed], [answer], evidence)
    assert result.verdict == expected
    if expected != Verdict.MET:
        assert (result.satisfied_parts, result.unsatisfied_parts) == (["A"], ["B"])


@pytest.mark.parametrize(
    ("met", "expected"),
    [
        # 충족 기준이 하나만 요구하면, 모델이 '개발'과 '운영'으로 나눠도 하나만 확인되면 충족이다
        ("Spring Boot로 REST API를 본인이 개발하거나 운영했다.", Verdict.MET),
        ("A나 B 가운데 하나를 본인이 활용했다.", Verdict.MET),
        # 함께 요구하면 나눈 부분이 모두 확인돼야 한다
        ("Spring Boot로 REST API를 본인이 개발하고 운영했다.", Verdict.NOT_MET),
    ],
)
def test_parts_of_an_either_requirement_need_only_one(
    criterion: Criterion, evidence: Evidence, met: str, expected: Verdict
) -> None:
    either = criterion.model_copy(update={"evaluation_rules": EvaluationRules(met=met, unmet="확인되지 않는다")})
    parts = [RequirementPart(part="REST API 개발", found=True), RequirementPart(part="REST API 운영", found=False)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})

    [result] = judge_answers([either], [answer], evidence)

    assert result.verdict == expected


@pytest.mark.parametrize(
    ("text", "baseless"),
    [
        ("검색 API 응답 속도 300% 개선", True),
        ("쿼리 최적화로 성능 5배 향상", True),
        ("'뷰티픽'에서 검색 API 응답 속도를 300% 개선했고, 성능을 5배 향상", True),  # 장소 '에서'는 기준이 아니다
        ("p95 640ms → 48ms (92% 단축)", False),
        ("응답 시간을 180ms에서 90ms로 줄였습니다", False),
        ("장애 0건", False),
        ("전년 대비 매출 20% 증가", False),
    ],
)
def test_numbers_without_a_baseline_are_not_metrics(text: str, baseless: bool) -> None:
    assert baseless_number(text) is baseless


def test_overstated_composite_keeps_a_card_summary(criterion: Criterion) -> None:
    # 검증이 충족을 부분 충족으로 낮춰도 카드 요약이 비지 않는다
    result = CriterionResult(
        criterion_id="Q-01",
        category=CriterionCategory.QUALIFICATION,
        text=criterion.text,
        important=False,
        criterion_type=CriterionType.COMPOSITE,
        verdict=Verdict.MET,
        reason="구현과 운영",
        brief="구현 · 운영 확인",
    )
    review = ClaimReview(id="Q-01", verdict="OVERSTATED", reason="운영 기록 없음", brief="구현은 확인, 운영은 미확인")

    [checked] = apply_verification([result], {"Q-01": review})

    assert (checked.verdict, checked.brief) == (Verdict.PARTIAL, "구현은 확인, 운영은 미확인")
