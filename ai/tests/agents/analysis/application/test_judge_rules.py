"""판정 프롬프트에 정한 기준이 빠지지 않았는지 본다. 문장이 아니라, 한 줄에 그 규칙의 말이 함께 있는지로 확인한다."""

import pytest

from hiremate_ai.agents.analysis.application.judge import CriterionVerdict, asks_career_years
from hiremate_ai.agents.analysis.application.judge_rules import (
    ATTITUDE_RULES,
    CAREER_RULES,
    CONDITION_RULES,
    DESIGN_RULES,
    EVIDENCE_RULES,
    JUDGE_RULES,
    PARTIAL_RULES,
    SCALE_RULES,
    judge_rules,
)
from hiremate_ai.agents.analysis.application.review import REVIEW_RULES, ClaimReview
from hiremate_ai.agents.analysis.application.rubric_draft import DRAFT_SYSTEM
from hiremate_ai.agents.analysis.application.types import Criterion, EvaluationRules
from hiremate_ai.contract import CriterionCategory, CriterionType


def has_rule(text: str, *words: str) -> bool:
    return any(all(word in line for word in words) for line in text.splitlines())


def _criterion(text: str, partial: str | None = None) -> Criterion:
    return Criterion(
        criterion_id="Q-01",
        category=CriterionCategory.QUALIFICATION,
        text=text,
        important=False,
        criterion_type=CriterionType.COMPOSITE if partial else CriterionType.SINGLE,
        evaluation_rules=EvaluationRules(met="그 일을 했다", partial=partial, unmet="확인되지 않는다"),
    )


@pytest.mark.parametrize(
    ("rules", "words"),
    [
        (EVIDENCE_RULES, ("만들거나", "바꾸거나", "정했다", "인정")),
        (EVIDENCE_RULES, ("쓰거나", "살펴보기만", "활용을 물을 때만")),
        (EVIDENCE_RULES, ("한 줄", "인정")),
        (EVIDENCE_RULES, ("맡았다는 말만", "흔적")),
        (EVIDENCE_RULES, ("여러 일로 읽혀", "분명하지 않은", "흔적")),
        (JUDGE_RULES, ("무엇을 했는지", "문서끼리 다르다", "UNKNOWN")),
        (EVIDENCE_RULES, ("있어야만 할 수 있는 일", "인정")),
        (JUDGE_RULES, ("TASK", "나란한 일", "A하고 B한")),
        (JUDGE_RULES, ("STEP", "A해 B한", "앞일")),
        (JUDGE_RULES, ("TASK가 하나라도", "모두 확인", "MET")),
        (JUDGE_RULES, ("도구", "분명하지 않거나", "UNKNOWN")),
        (JUDGE_RULES, ("CAREER", "인턴", "프리랜서")),
        (JUDGE_RULES, ("독학", "오픈소스", "UNKNOWN")),
        (JUDGE_RULES, ("기준 문장대로 판정",)),
        (DESIGN_RULES, ("바로 그 대상", "정했다", "인정")),
        (DESIGN_RULES, ("구현하거나", "불인정")),
        (DESIGN_RULES, ("더 큰 것", "불인정")),
        (SCALE_RULES, ("규모가 보이지 않으면", "UNKNOWN")),
        (CONDITION_RULES, ("나란한 일에 넣지 않고", "꼭 확인")),
        (ATTITUDE_RULES, ("실제로 한 일",)),
        (ATTITUDE_RULES, ("스스로 평가한 말", "UNKNOWN", "먼저")),
        (REVIEW_RULES, ("나란한 일은 하나만", "SUPPORTED")),
        (REVIEW_RULES, ("설계", "구현했다는 말만", "다른 대상", "UNSUPPORTED")),
        (REVIEW_RULES, ("태도", "스스로 평가한 말", "UNSUPPORTED")),
        (DRAFT_SYSTEM, ("나란한 일", "A하고 B한", "하나만 했어도 충족")),
        (DRAFT_SYSTEM, ("A해 B한", "뒤의 B")),
        (DRAFT_SYSTEM, ("설계", "바로 그 대상")),
        (DRAFT_SYSTEM, ("학위", "그 조건을 갖췄고")),
        (DRAFT_SYSTEM, ("규모", "드러난다")),
        (DRAFT_SYSTEM, ("태도", "실제로 했다")),
        (DRAFT_SYSTEM, ("설계 문서", "면접에서 확인")),
    ],
)
def test_confirmed_criteria_are_in_the_prompts(rules: str, words: tuple[str, ...]) -> None:
    assert has_rule(rules, *words)


def test_judging_and_reviewing_share_the_evidence_table() -> None:
    assert EVIDENCE_RULES in JUDGE_RULES and EVIDENCE_RULES in REVIEW_RULES


@pytest.mark.parametrize(
    ("criterion", "expected"),
    [
        (_criterion("API 개발 경험"), None),
        (_criterion("A와 B 작성 경험", partial="A만 했다"), PARTIAL_RULES),
        (_criterion("연동 규격을 설계한 경험"), DESIGN_RULES),
        (_criterion("대용량 데이터 처리 경험"), SCALE_RULES),
        (_criterion("학사 이상, 개발 경험"), CONDITION_RULES),
        (_criterion("Java 개발 경력 3년 이상"), CAREER_RULES),
        (_criterion("동료와 원활하게 소통하는 분"), ATTITUDE_RULES),
    ],
)
def test_special_rules_are_added_only_for_the_lines_that_need_them(criterion: Criterion, expected: str | None) -> None:
    plain = _criterion("API 개발 경험")
    text = judge_rules([plain, criterion], asks_career_years=asks_career_years)

    assert text.startswith(JUDGE_RULES)
    if expected is None:
        assert text == JUDGE_RULES
    else:
        assert expected in text


def test_the_model_writes_evidence_and_parts_before_the_verdict() -> None:
    order = list(CriterionVerdict.model_json_schema()["properties"])
    review = list(ClaimReview.model_json_schema()["properties"])

    assert order.index("evidence") < order.index("parts") < order.index("reason") < order.index("verdict")
    assert review.index("reason") < review.index("verdict")
    # 프롬프트의 출력 칸 설명도 같은 순서다
    columns = [name for name in order if f"\n- {name}:" in JUDGE_RULES]
    assert columns == sorted(columns, key=lambda name: JUDGE_RULES.index(f"\n- {name}:"))
    assert {"evidence", "sources", "parts", "reason", "verdict", "brief"} <= set(columns)


def test_common_rules_stay_short() -> None:
    # 규칙을 덧붙여 길어지면 표나 조건부 규칙으로 옮길 수 있는지 먼저 본다
    assert len(JUDGE_RULES) < 3200
