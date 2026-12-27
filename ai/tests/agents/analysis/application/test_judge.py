from dataclasses import replace

import pytest
from application_context import TODAY, YUMIN_API, verdict

from hiremate_ai.agents.analysis.application.extract import locate
from hiremate_ai.agents.analysis.application.judge import (
    CriteriaJudgement,
    Evidence,
    apply_verification,
    baseless_number,
    judge_answers,
    recheck_criteria,
    verification_claims,
)
from hiremate_ai.agents.analysis.application.parts import RequirementPart
from hiremate_ai.agents.analysis.application.review import ClaimReview
from hiremate_ai.agents.analysis.application.rubric_draft import fallback_rules
from hiremate_ai.agents.analysis.application.types import (
    Criterion,
    CriterionResult,
    EvaluationRules,
    Fact,
    Period,
    Quote,
    WorkSource,
)
from hiremate_ai.contract import (
    ApplicantDetail,
    CriterionCategory,
    CriterionType,
    DocumentType,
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


def _fact(evidence: Evidence, sentence: str) -> Fact:
    quote = locate(sentence, list(evidence.documents))
    assert quote is not None
    return Fact(kind="EXPERIENCE", statement="Java API를 개발했다.", quotes=[quote])


def test_met_is_kept_for_team_fact(criterion: Criterion, evidence: Evidence) -> None:
    # 본인이 했는지는 면접에서 가린다. 서류 판정은 근거가 받쳐 주면 충족 그대로다
    with_fact = replace(evidence, facts=[_fact(evidence, YUMIN_API)])
    answer = verdict("Q-01", "MET", YUMIN_API)
    [result] = judge_answers([criterion], [answer], with_fact)
    assert result.verdict == Verdict.MET


def test_quotes_keep_the_model_order(criterion: Criterion, evidence: Evidence) -> None:
    with_fact = replace(evidence, facts=[_fact(evidence, YUMIN_LATENCY)])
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


def _parts(*found: bool) -> list[RequirementPart]:
    return [RequirementPart(part=name, found=value) for name, value in zip("AB", found, strict=True)]


@pytest.mark.parametrize(
    "text", ["A와 B 작성 경험", "A/B 구축 경험", "A, B 활용 경험", "A 및 B 운영", "A 설계 \u00b7 B 구현"]
)
def test_one_of_the_listed_parts_is_enough(criterion: Criterion, evidence: Evidence, text: str) -> None:
    # 공고 한 줄은 하나의 단위다. 하나만 확인돼도 충족이고, 확인된 것과 안 보인 것을 결과에 남긴다
    listed = criterion.model_copy(update={"text": text, "evaluation_rules": fallback_rules(text)})
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": _parts(True, False)})

    [result] = judge_answers([listed], [answer], evidence)

    assert result.verdict == Verdict.MET
    assert (result.satisfied_parts, result.unsatisfied_parts) == (["A"], ["B"])
    assert result.brief == "A 확인, B 미확인"
    [claim] = verification_claims([result], evidence.documents, [listed])
    assert "하나만 확인돼도 충족" in claim.claim


def test_none_of_the_listed_parts_is_not_met(criterion: Criterion, evidence: Evidence) -> None:
    listed = criterion.model_copy(update={"text": "A와 B 작성 경험"})
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": _parts(False, False)})

    [result] = judge_answers([listed], [answer], evidence)

    assert result.verdict == Verdict.NOT_MET


def test_partial_answer_on_a_listed_line_is_met(criterion: Criterion, evidence: Evidence) -> None:
    # 부분 충족 기준 문장이 없는 줄이면, 모델이 일부만 봤다고 답해도 하나를 했으니 충족이다
    listed = criterion.model_copy(update={"text": "A와 B 작성 경험"})
    answer = verdict("Q-01", "PARTIAL", YUMIN_API)

    [result] = judge_answers([listed], [answer], evidence)

    assert result.verdict == Verdict.MET
    assert (result.satisfied_parts, result.unsatisfied_parts) == (["설계서 작성"], ["오류 처리 명세"])


@pytest.mark.parametrize(
    ("text", "met"),
    [
        # 나열이 아니라 도구나 대상을 붙인 한 가지 일이다. 빠진 부분은 그 일을 하지 않은 것이다
        ("Kotlin으로 API를 개발한 경험", "Kotlin으로 API를 개발했다"),
        # 담당자가 모두 요구한다고 확인한 문장은 그대로 따른다
        ("A와 B 작성 경험", "A와 B를 모두 작성했다"),
        ("A와 B 작성 경험", "A를 설계하고 B를 작성했다"),
    ],
)
def test_parts_that_belong_together_are_all_required(
    criterion: Criterion, evidence: Evidence, text: str, met: str
) -> None:
    rules = EvaluationRules(met=met, unmet="확인되지 않는다")
    strict = criterion.model_copy(update={"text": text, "evaluation_rules": rules})
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": _parts(True, False)})

    [result] = judge_answers([strict], [answer], evidence)

    assert result.verdict == Verdict.NOT_MET
    assert (result.satisfied_parts, result.unsatisfied_parts) == (["A"], ["B"])


def _line(criterion: Criterion, text: str) -> Criterion:
    return criterion.model_copy(update={"text": text, "evaluation_rules": fallback_rules(text)})


@pytest.mark.parametrize(
    ("tool", "expected"),
    [
        (RequirementPart(part="Java 기반", found=True, kind="TOOL"), Verdict.MET),
        # 한 일은 있는데 그 도구였는지 분명하지 않으면 확인 필요다
        (RequirementPart(part="Java 기반", found=False, kind="TOOL"), Verdict.UNKNOWN),
        # 다른 도구로 했다고 적혔으면 조건이 맞지 않는다
        (RequirementPart(part="Java 기반", found=False, kind="TOOL", differs=True), Verdict.NOT_MET),
        # 도구가 아닌 꾸미는 말(대상, 상황)은 꼭 맞아야 한다
        (RequirementPart(part="사내 서비스", found=False, kind="MODIFIER"), Verdict.NOT_MET),
    ],
)
def test_modifier_must_be_found_even_on_a_listed_line(
    criterion: Criterion, evidence: Evidence, tool: RequirementPart, expected: Verdict
) -> None:
    # 하나만 해도 되는 것은 나란히 적은 일끼리다
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": [tool, *_parts(True, False)]})

    [result] = judge_answers([_line(criterion, "Java 기반 API 개발/운영 경험")], [answer], evidence)

    assert result.verdict == expected
    if expected == Verdict.UNKNOWN:
        assert result.unknown_parts == ["Java 기반"]


@pytest.mark.parametrize("kind", ["TASK", "STEP"])
@pytest.mark.parametrize(
    ("analysed", "decided", "expected"),
    [(True, False, Verdict.NOT_MET), (False, True, Verdict.MET), (True, True, Verdict.MET)],
)
def test_the_later_work_of_a_sequence_is_required(
    criterion: Criterion, evidence: Evidence, kind: str, analysed: bool, decided: bool, expected: Verdict
) -> None:
    # 'A해 B한'은 뒤의 B를 해야 한다. 모델이 앞의 일을 나란한 일로 적어도 공고 글로 알아본다
    parts = [
        RequirementPart(part="요구사항 분석", found=analysed, kind=kind),
        RequirementPart(part="개발 범위 결정", found=decided),
    ]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})

    [result] = judge_answers([_line(criterion, "요구사항을 분석/확인해 개발 범위를 정한 경험")], [answer], evidence)

    assert result.verdict == expected


def test_side_by_side_work_needs_only_one(criterion: Criterion, evidence: Evidence) -> None:
    parts = [RequirementPart(part="연동 구현", found=True), RequirementPart(part="오류 처리 적용", found=False)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})

    [result] = judge_answers([_line(criterion, "연동을 구현하고 오류 처리를 적용한 경험")], [answer], evidence)

    assert result.verdict == Verdict.MET


@pytest.mark.parametrize(
    ("condition", "kind"),
    [("학사 학위", "CONDITION"), ("학사 학위", "TASK"), ("정보처리기사 자격증", "TASK"), ("3년 이상", "TASK")],
)
def test_condition_on_a_mixed_line_is_required(
    criterion: Criterion, evidence: Evidence, condition: str, kind: str
) -> None:
    # 연수, 학위, 자격증은 경험과 한 줄에 있어도 '하나만 해도 충족'에 들어가지 않는다
    line = _line(criterion, f"{condition}, API 개발 경험")

    def judged(*, has_condition: bool, has_work: bool) -> Verdict:
        parts = [
            RequirementPart(part=condition, found=has_condition, kind=kind),
            RequirementPart(part="API 개발", found=has_work),
        ]
        answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})
        return judge_answers([line], [answer], evidence)[0].verdict

    assert judged(has_condition=False, has_work=True) == Verdict.NOT_MET
    assert judged(has_condition=True, has_work=False) == Verdict.NOT_MET
    assert judged(has_condition=True, has_work=True) == Verdict.MET


def test_career_years_on_a_mixed_line_are_counted_by_code(criterion: Criterion, evidence: Evidence) -> None:
    # 모델이 기간을 확인하지 못했다고 적어도 연수는 경력표로 센다. 모자라면 한 일이 있어도 충족이 아니다
    line = _line(criterion, "경력 3년 이상, API 개발/운영 경험")
    parts = [RequirementPart(part="경력 3년 이상", found=False, kind="CONDITION"), *_parts(True, False)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts, "career_periods": [1]})

    def judged(start: str) -> CriterionResult:
        period = Period(
            company="가상상사",
            role="개발",
            kind="EMPLOYMENT",
            start=start,
            end=None,
            months=1,
            quote=Quote(document=DocumentType.RESUME, sentence="가상상사"),
        )
        return judge_answers([line], [answer], replace(evidence, periods=[period]))[0]

    assert judged("2015-01").verdict == Verdict.MET
    assert judged(f"{TODAY.year}-01").verdict == Verdict.NOT_MET


GRADUATING = "가상대학교 컴퓨터공학 학사 졸업 예정"


@pytest.mark.parametrize(
    ("text", "accepts", "expected"),
    [
        ("학사 학위 보유", False, Verdict.UNKNOWN),
        ("학사 학위 보유", True, Verdict.MET),
        ("학위 또는 이에 준하는 경험", False, Verdict.MET),
        ("API 개발 경험", False, Verdict.MET),
    ],
)
def test_expected_graduation_needs_the_posting_to_accept_it(
    criterion: Criterion, evidence: Evidence, text: str, accepts: bool, expected: Verdict
) -> None:
    degree = _line(criterion, text).model_copy(update={"criterion_type": CriterionType.CONDITION})
    document = evidence.documents[0].model_copy(update={"text": GRADUATING})
    student = replace(evidence, documents=[document], accepts_expected_graduates=accepts)

    [result] = judge_answers([degree], [verdict("Q-01", "MET", GRADUATING)], student)

    assert result.verdict == expected
    if expected == Verdict.UNKNOWN:
        assert "졸업 예정" in result.reason


@pytest.mark.parametrize("level", ["MET", "PARTIAL", "NO_RECORD"])
@pytest.mark.parametrize("kind", ["SCALE", "TASK"])
def test_work_without_visible_scale_needs_checking(
    criterion: Criterion, evidence: Evidence, level: str, kind: str
) -> None:
    # 한 일은 있는데 규모가 안 보이면 확인 필요다. 모델이 규모 부분의 종류를 잘못 써도 공고 줄의 규모 말로 알아본다
    text = "대용량 트래픽 분석/개선 경험"
    scaled = criterion.model_copy(update={"text": text, "evaluation_rules": fallback_rules(text)})
    parts = [RequirementPart(part="대용량 트래픽", found=False, kind=kind), *_parts(True, False)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"verdict": level, "parts": parts})
    visible = [parts[0].model_copy(update={"found": True}), *parts[1:]]

    [result] = judge_answers([scaled], [answer], evidence)
    [met] = judge_answers([scaled], [answer.model_copy(update={"verdict": "MET", "parts": visible})], evidence)

    assert result.verdict == Verdict.UNKNOWN
    assert result.unknown_parts == ["대용량 트래픽"]
    assert result.brief == "A 확인, 대용량 트래픽 확인 필요"
    assert met.verdict == Verdict.MET


def test_scale_word_as_the_object_is_a_plain_task(criterion: Criterion, evidence: Evidence) -> None:
    # '규모 산정'의 규모는 큰 규모를 요구하는 말이 아니다
    text = "사업 규모 산정/일정 수립 경험"
    listed = criterion.model_copy(update={"text": text, "evaluation_rules": fallback_rules(text)})
    parts = [RequirementPart(part="사업 규모 산정", found=False), RequirementPart(part="일정 수립", found=True)]
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": parts})

    [result] = judge_answers([listed], [answer], evidence)

    assert result.verdict == Verdict.MET


@pytest.mark.parametrize("level", ["MET", "PARTIAL"])
def test_missing_career_is_not_a_missing_part(criterion: Criterion, evidence: Evidence, level: str) -> None:
    # 회사에서 했는지는 부분으로 세지 않는다. 비경력 근거뿐인지는 sources가 가른다
    text = "Kotlin API 개발 실무 경험"
    practical = criterion.model_copy(update={"text": text, "evaluation_rules": fallback_rules(text)})
    source = WorkSource(place="개인 프로젝트", kind="NON_CAREER", clue=YUMIN_API)
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(
        update={
            "verdict": level,
            "sources": [source],
            "parts": [
                RequirementPart(part="Kotlin API 개발", found=True),
                RequirementPart(part="실무", found=False, kind="MODIFIER"),
            ],
            "satisfied_parts": ["Kotlin API 개발"],
            "unsatisfied_parts": ["회사 실무 경험"],
        }
    )
    other = answer.model_copy(update={"verdict": "PARTIAL", "parts": [], "unsatisfied_parts": ["Kotlin 사용"]})

    [result] = judge_answers([practical], [answer], evidence)
    [unclear] = judge_answers([practical], [other], evidence)

    assert (result.verdict, result.unsatisfied_parts) == (Verdict.MET, [])
    # 다른 것이 빠졌다는 부분 충족은 충족으로 올리지 않는다
    assert unclear.verdict == Verdict.UNKNOWN


def test_confirmed_partial_sentence_is_followed(criterion: Criterion, evidence: Evidence) -> None:
    # 담당자가 'A만 했으면 부분 충족'이라고 확인한 줄은 새 기본 규칙으로 올리지 않는다
    confirmed = criterion.model_copy(
        update={
            "text": "A와 B 작성 경험",
            "criterion_type": CriterionType.COMPOSITE,
            "evaluation_rules": EvaluationRules(met="A와 B를 했다", partial="A만 했다", unmet="둘 다 없다"),
        }
    )
    by_parts = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": _parts(True, False)})

    for answer in (by_parts, verdict("Q-01", "PARTIAL", YUMIN_API)):
        [result] = judge_answers([confirmed], [answer], evidence)
        assert result.verdict == Verdict.PARTIAL


def test_condition_never_gets_partial(criterion: Criterion, evidence: Evidence) -> None:
    condition = criterion.model_copy(update={"text": "A와 B 자격 보유", "criterion_type": CriterionType.CONDITION})

    [result] = judge_answers([condition], [verdict("Q-01", "PARTIAL", YUMIN_API)], evidence)

    assert result.verdict == Verdict.UNKNOWN
    assert "부분 충족" in result.reason


@pytest.mark.parametrize(
    "met",
    [
        # 충족 기준이 하나만 요구하면, 모델이 '개발'과 '운영'으로 나눠도 하나만 확인되면 충족이다
        "Spring Boot로 REST API를 개발하거나 운영했다.",
        "A나 B 가운데 하나를 활용했다.",
        "A와 B 가운데 하나를 활용했다.",
    ],
)
def test_parts_of_an_either_requirement_need_only_one(criterion: Criterion, evidence: Evidence, met: str) -> None:
    either = criterion.model_copy(update={"evaluation_rules": EvaluationRules(met=met, unmet="확인되지 않는다")})
    answer = verdict("Q-01", "MET", YUMIN_API).model_copy(update={"parts": _parts(True, False)})

    [result] = judge_answers([either], [answer], evidence)

    assert result.verdict == Verdict.MET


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
