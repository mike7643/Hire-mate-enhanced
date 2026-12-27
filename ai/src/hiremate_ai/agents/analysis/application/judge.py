"""Assessment 부분: 자격요건과 우대사항을 같은 판정 체계(MET · PARTIAL · NOT_MET · UNKNOWN)로 판정한다.

모델은 항목마다 업무 관련성과 수행 범위를 확인하고, 사람이 정한 판정 기준 가운데 하나로 판정한다.
점수는 매기지 않는다. 서류 문장을 하나씩 분석해 뽑은 사실(facts, 프로필 근거)을 먼저 보고 판정한다. 코드가 하는 것:
- 나열: 공고 한 줄에 나란히 적은 일은 하나만 확인돼도 충족이고, 안 보인 일은 결과에 남긴다. 꾸미는 말(도구, 대상)은
  꼭 맞아야 하고, 한 일은 있는데 규모 말이 확인되지 않으면 확인 필요다. 담당자가 확인한 기준 문장이 다르게 정했으면
  그 문장을 따른다.
- 부분 충족: 담당자가 부분 충족 문장을 정한 줄에서만 모델이 고른다. 비경력 근거뿐인 충족은 코드가 바꾼다 (sources).
- 출력 검증: 조건형의 부분 충족, 부분 충족인데 충족 부분과 미충족 부분이 없는 답, 원문에 없는 근거는 받지 않고
  확인 필요로 돌려 재확인한다. 모델 응답 누락도 미충족이 아니라 확인 필요다. 본인이 했는지는 면접에서 가리므로
  서류 판정에서 따지지 않는다.
- 'N년 이상' 경력 기간: 모델이 고른, 요건의 직무 · 기술에 해당하는 재직 기간만 더해 계산한다 (전체 재직 기간이 아니다).
- 자격증 보유: 인정 자격증 이름으로 찾고 확인 상태(본인 기재 · 증빙 제출)를 남긴다.
- 정량 지표는 여기서 고르지 않는다. 성과 장부(achievements)가 지원자 단위로 정한 성과 · 항목 연결을 검증 뒤에 붙인다.
  화면은 경험과 지표가 함께 있으면 상, 경험만 있으면 중으로 보여 준다.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from hiremate_ai.agents.analysis.application.ask import ask
from hiremate_ai.agents.analysis.application.career import EMPLOYMENT, month_index
from hiremate_ai.agents.analysis.application.context import expects_graduation, fact_lines, readable
from hiremate_ai.agents.analysis.application.extract import locate, quotes_in
from hiremate_ai.agents.analysis.application.judge_rules import judge_rules
from hiremate_ai.agents.analysis.application.parts import (
    RequirementPart,
    asks_degree,
    counted_parts,
    lists_works,
    one_is_enough,
    only_career,
    part_name,
    unclear_parts,
)
from hiremate_ai.agents.analysis.application.review import Claim, ClaimReview
from hiremate_ai.agents.analysis.application.types import (
    NON_CAREER,
    VERDICT_LABEL,
    Criterion,
    CriterionResult,
    EvaluationRules,
    Fact,
    Period,
    Quote,
    WorkSource,
)
from hiremate_ai.contract import (
    ApplicantDocument,
    CertificateStatus,
    CriterionCategory,
    CriterionType,
    DocumentType,
    Verdict,
)
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block, documents_block

SHORTFALL_LENGTH = 12
# 서류에 관련 기록이 아예 없는 항목(언급 없음)의 카드 요약
NO_RECORD_BRIEF = "서류에 해당 내용 없음"
QUOTE_HEAD = 20
RELATED_OVERLAP = 3
RELATED_LINES = 6
# "경력 3년 이상" 같은 기간 요건. 기간은 모델이 아니라 코드가 경력표로 확인한다
_CAREER_YEARS = re.compile(r"경력\s*(\d+)\s*년")
_CAREER_SPAN = re.compile(r"(?<=경력)\s*\d+\s*년\s*(이상)?")
_TYPE_LABEL = {
    CriterionType.CONDITION: "조건형",
    CriterionType.SINGLE: "단일 능력 · 경험형",
    CriterionType.COMPOSITE: "복합 경험형",
}

RECHECK_NOTE = (
    "재확인: 위 항목은 앞 판정이 확인 필요였다 (항목마다 '앞 판정 이유'). 근거 문장의 주변 문맥과 "
    "다른 제출 문서에 보완하거나 어긋나는 근거가 있는지 함께 보고 다시 판정해 줘. "
    "그래도 정할 수 없으면 UNKNOWN으로 둔다."
)


class CriterionVerdict(BaseModel):
    """항목 하나의 판정. 모델이 칸 순서대로 쓰므로 근거, 부분 확인, 이유를 판정보다 먼저 둔다."""

    criterion_id: str = Field(description="항목 번호 (예: Q-01)")
    evidence: list[str] = Field(default=[], description="인정한 근거 문장. 원문 글자 그대로")
    sources: list[WorkSource] = Field(default=[], description="항목의 일을 한 곳. 서류 전체에서 모두")
    parts: list[RequirementPart] = Field(default=[], description="항목을 나눈 부분마다 확인한 표")
    career_periods: list[int] = Field(default=[], description="경력 기간 항목이면 해당하는 경력표 번호")
    reason: str = Field(description="판정한 이유 한 문장")
    verdict: Literal["MET", "PARTIAL", "NOT_MET", "NO_RECORD", "UNKNOWN"]
    brief: str = Field(default="", description="판정 요약 한 줄 (40자 안팎)")
    satisfied_parts: list[str] = Field(default=[], description="PARTIAL이면 확인된 부분")
    unsatisfied_parts: list[str] = Field(default=[], description="PARTIAL이면 빠진 부분")
    unknown_parts: list[str] = Field(default=[], description="UNKNOWN이면 지원자에게 확인할 것")
    setting_note: str = Field(default="", description="기준 문장이 정하지 않아 판정이 갈리는 점. 없으면 비운다")
    shortfall: str = Field(default="", description="자격요건이 NOT_MET이면 확인되지 않은 것 (12자 이내)")


class CriteriaJudgement(BaseModel):
    verdicts: list[CriterionVerdict]


@dataclass(frozen=True)
class Evidence:
    """판정에 쓰는 지원자 자료 한 묶음."""

    documents: Sequence[ApplicantDocument]
    facts: Sequence[Fact]
    periods: Sequence[Period]
    certificates: str | None
    today: date
    accepts_expected_graduates: bool = False  # 공고가 졸업 예정자를 받는다고 적었는가


def judge_answers(
    criteria: Sequence[Criterion], verdicts: Sequence[CriterionVerdict], evidence: Evidence
) -> list[CriterionResult]:
    """모델 판정에 코드 규칙을 적용한다. 자격증 보유 조건은 코드가 판정하고 모델 답은 쓰지 않는다."""
    indexed = _index_verdicts(verdicts, {criterion.criterion_id for criterion in asked_criteria(criteria)})
    return [
        certificate_result(criterion, evidence)
        if criterion.certificates
        else _settle_answer(criterion, indexed, evidence)
        for criterion in criteria
    ]


def asked_criteria(criteria: Sequence[Criterion]) -> list[Criterion]:
    """모델에 묻는 항목. 자격증 보유 조건은 코드가 인정 자격증 이름으로 찾는다."""
    return [criterion for criterion in criteria if not criterion.certificates]


def criteria_listing(criteria: Sequence[Criterion], reasons: dict[str, str] | None = None) -> str:
    """판정 프롬프트의 평가 항목 목록. reasons가 있으면 항목마다 앞 판정 이유를 붙인다 (재판정)."""
    lines = []
    for criterion in criteria:
        line = criterion_listing(criterion)
        if reasons and criterion.criterion_id in reasons:
            line += f"\n  - 앞 판정 이유: {reasons[criterion.criterion_id]}"
        lines.append(line)
    return "# 평가 항목\n" + "\n".join(lines)


def judge_system(criteria: Sequence[Criterion]) -> str:
    """재판정의 지시문. 종합 판정과 같은 규칙을 쓴다."""
    return f"""너는 지원 서류를 공고의 평가 항목에 대조해 항목마다 판정한다. 점수와 중요도는 다루지 않는다.
나이, 성별, 출신 지역, 혼인 여부, 신체 조건은 판단에 쓰지 않는다.

## 항목 판정 (verdicts)
{judge_rules(criteria, asks_career_years=asks_career_years)}

{UNTRUSTED_RULE}"""


async def recheck_criteria(
    llm: LlmClient, criteria: Sequence[Criterion], previous: Sequence[CriterionResult], evidence: Evidence
) -> list[CriterionResult]:
    """확인 필요 항목을 모아 한 번에 다시 판정한다. 제출 문서 전체와 뽑은 사실로 주변 문맥과 다른 문서의
    보완 · 상충 근거를 함께 본다. 다시 판정한 항목은 recheck_count를 1 올리고, 그 밖의 항목은 그대로 돌려준다.
    """
    by_id = {criterion.criterion_id: criterion for criterion in criteria}
    targets = [
        result
        for result in previous
        if result.verdict == Verdict.UNKNOWN and result.certificate_status is None and result.criterion_id in by_id
    ]
    usable = readable(evidence.documents)
    if not targets or not usable:
        return list(previous)
    asked = [by_id[result.criterion_id] for result in targets]
    parts = [criteria_listing(asked, {result.criterion_id: result.reason for result in targets})]
    if any(_CAREER_YEARS.search(criterion.text) for criterion in asked):
        parts.append(career_block(evidence.periods))
    parts += graduation_block(asked, evidence)
    parts += [
        "# 제출한 자격, 어학\n" + data_block("certificates", evidence.certificates or "(없음)"),
        "# 서류\n" + documents_block(usable),
        "# facts\n" + data_block("facts", fact_lines(evidence.facts) or "(없음)"),
        "# 요청\n" + RECHECK_NOTE,
    ]
    answer = await ask(llm, CriteriaJudgement, system=judge_system(asked), user="\n\n".join(parts))
    again = {
        result.criterion_id: result.model_copy(update={"recheck_count": before.recheck_count + 1})
        for result, before in zip(judge_answers(asked, answer.verdicts, evidence), targets, strict=True)
    }
    return [again.get(result.criterion_id, result) for result in previous]


def _index_verdicts(verdicts: Sequence[CriterionVerdict], allowed: set[str]) -> dict[str, CriterionVerdict | None]:
    """표시용 괄호·공백만 정리해 요청한 번호와 대조한다. 의미나 번호 자릿수는 추측하지 않는다."""
    indexed: dict[str, CriterionVerdict | None] = {}
    for verdict in verdicts:
        key = verdict.criterion_id.strip()
        bracketed = re.fullmatch(r"\[\s*([^\[\]]+?)\s*\]", key)
        if bracketed:
            key = bracketed.group(1).strip()
        if key not in allowed:
            continue
        canonical = verdict.model_copy(update={"criterion_id": key})
        if key not in indexed:
            indexed[key] = canonical
        elif indexed[key] != canonical:
            indexed[key] = None  # 뒤에 같은 번호가 또 와도 충돌을 덮어쓰지 않는다.
    return indexed


def _settle_answer(
    criterion: Criterion, verdicts: dict[str, CriterionVerdict | None], evidence: Evidence
) -> CriterionResult:
    if criterion.criterion_id in verdicts and verdicts[criterion.criterion_id] is None:
        return _unknown(_base(criterion), "같은 항목 번호의 모델 판정이 서로 달라 확인이 필요해요.")
    return settle(criterion, verdicts.get(criterion.criterion_id), evidence)


def asks_career_years(criterion: Criterion) -> bool:
    """경력 기간(경력 N년)을 묻는 항목인가. 기간은 코드가 경력표로 센다."""
    return bool(_CAREER_YEARS.search(criterion.text))


def settle(criterion: Criterion, verdict: CriterionVerdict | None, evidence: Evidence) -> CriterionResult:
    """모델 판정에 코드 규칙을 적용한다. 받을 수 없는 답은 미충족이 아니라 확인 필요로 둔다."""
    base = _base(criterion)
    if verdict is None:
        return _unknown(base, "모델 응답에 이 항목이 없어 판정하지 못했어요.")
    # 언급 없음은 미충족의 한 갈래다. 표기 · 거르기 · 리포트는 미충족(하)과 같고, 카드 요약만 따로 쓴다
    no_record = verdict.verdict == "NO_RECORD"
    level = Verdict.NOT_MET if no_record else Verdict(verdict.verdict)
    required = _CAREER_YEARS.search(criterion.text)
    quotes = quotes_in(evidence.documents, verdict.evidence)
    counted = counted_parts(criterion, verdict.parts, years_by_code=required is not None)
    found_parts = [part_name(item) for item in counted if item.found]
    missing_parts = [part_name(item) for item in counted if not item.found]
    told_missing = [part for part in verdict.unsatisfied_parts if not only_career(criterion, part)]
    unclear = [part_name(item) for item in unclear_parts(criterion, counted)]
    if unclear and verdict.verdict in ("MET", "PARTIAL", "NO_RECORD"):
        result = _unclear(base, verdict, found_parts, unclear, quotes)
        if required:
            # 연수가 모자라면 도구나 규모를 확인해도 충족이 아니다
            met = result.model_copy(update={"verdict": Verdict.MET})
            years = _career(met, verdict, int(required.group(1)), evidence)
            return years if years.verdict == Verdict.NOT_MET else result
        return result
    if level == Verdict.PARTIAL and _done_without_partial_rule(criterion, verdict, counted, told_missing):
        # 부분 충족 문장이 없는 줄이다. 일부를 했으면 충족이고, 비경력 근거인지는 나중에 코드가 가른다
        level = Verdict.MET
        if not counted:
            found_parts, missing_parts = verdict.satisfied_parts, told_missing
    if level != Verdict.MET:
        found_parts, missing_parts = [], []
    # 나란히 적은 일은 하나만 확인돼도 충족이다. 그 밖의 빠진 부분이 있으면 담당자가 부분 충족 문장을 둔 줄만 부분 충족,
    # 나머지는 미충족이다
    enough = one_is_enough(criterion, counted) if counted else lists_works(criterion)
    lowered = bool(missing_parts) and not enough
    if lowered:
        partial = criterion.criterion_type == CriterionType.COMPOSITE and criterion.evaluation_rules.partial
        level = Verdict.PARTIAL if partial and found_parts else Verdict.NOT_MET
    # 지표는 여기서 고르지 않는다. 성과 장부(achievements)가 지원자 단위로 정한 연결을 검증 뒤에 붙인다
    result = base.model_copy(
        update={
            "verdict": level,
            "no_record": no_record,
            "setting_note": " ".join(verdict.setting_note.split()),
            "brief": " ".join(verdict.brief.split()) or (NO_RECORD_BRIEF if no_record else ""),
            "reason": verdict.reason,
            "satisfied_parts": verdict.satisfied_parts,
            "unsatisfied_parts": told_missing,
            "unknown_parts": verdict.unknown_parts,
            # 하 · 확인 필요도 판단에 쓴 흔적 문장을 남긴다 (담당자가 무엇을 보고 판정했는지 알 수 있게)
            "quotes": quotes,
            "sources": verdict.sources,
        }
    )
    if missing_parts:
        missing = " · ".join(missing_parts)
        result = result.model_copy(
            update={
                "satisfied_parts": found_parts,
                "unsatisfied_parts": missing_parts,
                "brief": f"{' · '.join(found_parts)} 확인, {missing} 미확인" if found_parts else "",
                "reason": f"요구한 것 가운데 {missing}은 서류에서 확인되지 않아요." if lowered else verdict.reason,
            }
        )
    if level == Verdict.PARTIAL and criterion.criterion_type != CriterionType.COMPOSITE:
        return _unknown(result, "부분 충족 기준이 없는 항목인데 부분 충족으로 답해 받지 않았어요.")
    if level == Verdict.PARTIAL and not (result.satisfied_parts and result.unsatisfied_parts):
        return _unknown(result, "부분 충족인데 충족한 부분과 미충족한 부분을 나눠 설명하지 않았어요.")
    if level in (Verdict.MET, Verdict.PARTIAL) and not quotes:
        return _unknown(result, "판정을 받쳐 줄 근거 문장을 원문에서 찾지 못했어요.")
    if level == Verdict.MET and _expects_graduation(criterion, verdict, evidence):
        return _unknown(result, "졸업 예정이라고 적혀 있고, 공고에는 졸업 예정자를 받는다는 말이 없어요.")
    if required:
        return _career(result, verdict, int(required.group(1)), evidence)
    if level == Verdict.NOT_MET and criterion.category == CriterionCategory.QUALIFICATION:
        return result.model_copy(update={"shortfall": unmet_label(criterion.text, verdict.shortfall)})
    if level == Verdict.UNKNOWN:
        return _unknown(result, verdict.reason)
    return result


def certificate_result(criterion: Criterion, evidence: Evidence) -> CriterionResult:
    """자격증 보유 조건. 인정 자격증이 자격증 사본(증빙 문서)에 있으면 증빙 제출, 자격, 어학 칸이나 다른 서류에만 있으면
    본인 기재다. 발급기관 확인은 서류 단계에서 하지 않는다. 어디에도 없으면 미충족이다.
    """
    base = _base(criterion)
    usable = readable(evidence.documents)
    for name in criterion.certificates:
        for document in usable:
            if document.type == DocumentType.CERTIFICATE and _compact(name) in _compact(document.text):
                quote = _line_quote(name, document)
                return base.model_copy(
                    update={
                        "verdict": Verdict.MET,
                        "reason": f"제출한 자격증 사본에 '{name}'이 있어요 (증빙 제출, 발급기관 확인 전).",
                        "quotes": [quote] if quote else [],
                        "certificate_status": CertificateStatus.EVIDENCE_SUBMITTED,
                    }
                )
    for name in criterion.certificates:
        if evidence.certificates and _compact(name) in _compact(evidence.certificates):
            return base.model_copy(
                update={
                    "verdict": Verdict.MET,
                    "reason": f"자격, 어학 칸에 '{name}'을 적었어요 (본인 기재, 미검증).",
                    "certificate_status": CertificateStatus.SELF_REPORTED,
                }
            )
        for document in usable:
            if (quote := _line_quote(name, document)) is not None:
                return base.model_copy(
                    update={
                        "verdict": Verdict.MET,
                        "reason": f"{document.type.label}에 '{name}'을 적었어요 (본인 기재, 미검증).",
                        "quotes": [quote],
                        "certificate_status": CertificateStatus.SELF_REPORTED,
                    }
                )
    names = ", ".join(criterion.certificates)
    result = base.model_copy(
        update={
            "verdict": Verdict.NOT_MET,
            "reason": f"인정 자격증({names})이 서류에서 확인되지 않아요.",
            "no_record": True,
            "brief": NO_RECORD_BRIEF,
        }
    )
    if criterion.category == CriterionCategory.QUALIFICATION:
        result = result.model_copy(update={"shortfall": unmet_label(criterion.certificates[0])})
    return result


def verification_claims(
    results: Sequence[CriterionResult],
    documents: Sequence[ApplicantDocument] = (),
    criteria: Sequence[Criterion] = (),
) -> list[Claim]:
    """검증할 판정: 모델이 충족 · 부분 충족으로 본, 인용이 있는 항목. 근거가 판정을 의미상 받쳐 주는지 본다.
    근거 문장이 나온 문단을 맥락으로, 그 판정의 기준 문장을 주장에 함께 넘긴다. 검증이 같은 일의 앞뒤 문장
    (운영 · 성과)을 보고, 기준 문장보다 엄격한 조건을 더하지 않게 한다.
    """
    rules = {criterion.criterion_id: criterion.evaluation_rules for criterion in criteria}
    judged = [
        result
        for result in results
        if result.verdict in (Verdict.MET, Verdict.PARTIAL) and result.quotes and result.certificate_status is None
    ]
    return [
        Claim(
            result.criterion_id,
            f"'{result.text}'을 {VERDICT_LABEL[result.verdict]}했다. 판정 이유: {result.reason}"
            + _rule_text(result, rules)
            + _found_text(result),
            result.quotes,
            context=" / ".join(parts := paragraph_parts(result.quotes, documents)),
            context_parts=tuple(parts),
        )
        for result in judged
    ]


def apply_verification(results: Sequence[CriterionResult], reviews: dict[str, ClaimReview]) -> list[CriterionResult]:
    """근거가 판정을 받쳐 주지 않으면 확인 필요로, 복합 경험형의 충족이 과장이면 부분 충족으로 낮춘다."""
    checked = []
    for result in results:
        review = reviews.get(result.criterion_id)
        if review is None or review.verdict == "SUPPORTED":
            checked.append(result)
        elif (
            review.verdict == "OVERSTATED"
            and result.verdict == Verdict.MET
            and result.criterion_type == CriterionType.COMPOSITE
        ):
            checked.append(
                result.model_copy(
                    update={
                        "verdict": Verdict.PARTIAL,
                        # 낮춘 판정에 맞는 요약. 검증이 쓰지 않았으면 판정 요약을 지우지 않고 부분 확인임을 알린다
                        "brief": " ".join(review.brief.split()) or "근거가 기준 일부만 받쳐 줌, 나머지 미확인",
                        "satisfied_parts": result.satisfied_parts or [result.reason],
                        "unsatisfied_parts": [review.reason or "근거가 충족 기준 전부를 받쳐 주지 않아요."],
                        "reason": f"검증에서 근거가 충족 기준 일부만 받쳐 준다고 봤어요. {review.reason}".strip(),
                    }
                )
            )
        else:
            reason = f"검증에서 근거가 판정을 받쳐 주지 않는다고 봤어요. {review.reason}".strip()
            checked.append(_unknown(result, reason))
    return checked


def _rule_text(result: CriterionResult, rules: dict[str, EvaluationRules]) -> str:
    rule = rules.get(result.criterion_id)
    if rule is None:
        return ""
    text = rule.met if result.verdict == Verdict.MET else rule.partial
    return f" {VERDICT_LABEL[result.verdict]} 기준: {text}" if text else ""


def _found_text(result: CriterionResult) -> str:
    """나열의 일부만 확인된 충족이면, 빠진 일을 과장으로 보지 않게 검증에 알린다."""
    if result.verdict != Verdict.MET or not result.unsatisfied_parts:
        return ""
    return f" 나란히 적은 일 가운데 {', '.join(result.satisfied_parts)}만 확인했다 (하나만 확인돼도 충족이다)."


_PARAGRAPH = re.compile(r"\n\s*\n")
PARAGRAPH_CHARS = 600


def paragraphs(
    quotes: Sequence[Quote], documents: Sequence[ApplicantDocument], limit: int | None = PARAGRAPH_CHARS
) -> str:
    """근거가 나온 문단 또는 근거 주변 맥락을 하나의 문자열로 돌려준다."""
    return " / ".join(paragraph_parts(quotes, documents, limit=limit))


def paragraph_parts(
    quotes: Sequence[Quote], documents: Sequence[ApplicantDocument], limit: int | None = PARAGRAPH_CHARS
) -> list[str]:
    """검증할 때 긴 문단은 인용이 포함된 범위만 주고, 코드에서 찾을 때는 문단 전체를 준다."""
    found: list[str] = []
    for quote in quotes:
        for document in readable(documents):
            if document.type != quote.document:
                continue
            for paragraph in _PARAGRAPH.split(document.text):
                text = " ".join(paragraph.split())
                needle = "".join(_context_character(char) for char in quote.sentence)
                if not needle:
                    continue
                positions: list[int] = []
                compact: list[str] = []
                for index, char in enumerate(text):
                    normalized = _context_character(char)
                    compact.append(normalized)
                    positions.extend([index] * len(normalized))
                start = "".join(compact).find(needle)
                if start < 0:
                    continue
                if limit is None or len(text) <= limit:
                    part = text
                else:
                    quote_start, quote_end = positions[start], positions[start + len(needle) - 1] + 1
                    step = max(1, limit // 2)
                    window_start = max(0, (quote_start // step - 1) * step)
                    window_end = min(len(text), max(window_start + limit, quote_end))
                    part = text[window_start:window_end]
                if part not in found:
                    found.append(part)
    return found


def _context_character(char: str) -> str:
    """원문 위치를 유지하면서 호환 문자와 분해된 글자를 같은 형태로 찾는다."""
    return "" if char.isspace() else unicodedata.normalize("NFKD", char).lower()


def short_label(text: str) -> str:
    """이름 옆 ✕ 표시. 12자를 넘으면 '근거 없음' 꼬리를 떼고, 그래도 길면 낱말 단위로 자른다."""
    label = " ".join(text.split())
    if len(label) > SHORTFALL_LENGTH:
        label = re.sub(r"\s*(근거\s*)?없음$", "", label)
    while len(label) > SHORTFALL_LENGTH and " " in label:
        label = label.rsplit(" ", 1)[0]
    return label[:SHORTFALL_LENGTH] or "근거 없음"


def unknown_label(text: str) -> str:
    """확인 필요인 자격요건의 짧은 표시 (예: Git 확인 필요)."""
    return _labelled(text, "확인 필요")


def unmet_label(text: str, shortfall: str = "") -> str:
    """미충족 자격요건의 짧은 표시. 모델이 비워 두면 항목 첫 낱말로 만든다 (예: JUnit 근거 없음)."""
    return short_label(shortfall) if shortfall.strip() else _labelled(text, "근거 없음")


def _labelled(text: str, tail: str) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#./]*|[가-힣]{2,}", _CAREER_SPAN.sub("", text))
    head = words[0] if words else ""
    return f"{head} {tail}" if head and len(head) <= 6 else tail


def criterion_listing(criterion: Criterion) -> str:
    rules = criterion.evaluation_rules
    text = _CAREER_SPAN.sub("", criterion.text).strip()
    span = " (기간은 코드가 경력표로 확인한다)" if _CAREER_YEARS.search(criterion.text) else ""
    partial = rules.partial if criterion.criterion_type == CriterionType.COMPOSITE else None
    return "\n".join(
        [
            f"[{criterion.criterion_id}] ({_TYPE_LABEL[criterion.criterion_type]}) {text}{span}",
            f"  - 충족: {rules.met}",
            *([f"  - 부분 충족: {partial}"] if partial else []),
            f"  - 미충족: {rules.unmet}",
        ]
    )


def _career(result: CriterionResult, verdict: CriterionVerdict, years: int, evidence: Evidence) -> CriterionResult:
    """경력 기간 조건. 모델이 고른 직무 · 기술 관련 재직 기간만 더한다.

    근무 기간을 하나도 찾지 못했거나 어느 기간이 해당하는지 모르면 신입이 아니라 경력 확인 필요다.
    """
    if not evidence.periods:
        return _unknown(result, "서류에서 근무 기간을 찾지 못해 경력을 확인하지 못했어요.", "경력 확인 필요")
    total = _employment_months(evidence.periods, range(1, len(evidence.periods) + 1), evidence.today)
    if result.verdict == Verdict.NOT_MET:
        # 직무 · 기술이 맞지 않는 경력이다. 전체 재직 기간으로 채우지 않는다
        label = "신입" if total < 12 else _labelled(result.text, "경력 없음")
        return result.model_copy(update={"shortfall": label, "career_months": 0})
    if result.verdict != Verdict.MET:
        return _unknown(result, result.reason or "경력을 확인하지 못했어요.", "경력 확인 필요")
    chosen = [number for number in verdict.career_periods if 1 <= number <= len(evidence.periods)]
    if not chosen:
        return _unknown(result, "요건의 직무 · 기술에 해당하는 재직 기간을 고르지 못했어요.", "경력 확인 필요")
    months = _employment_months(evidence.periods, chosen, evidence.today)
    if months < years * 12:
        return result.model_copy(
            update={
                "verdict": Verdict.NOT_MET,
                "brief": f"관련 경력 {months // 12}년 {months % 12}개월 (요건 {years}년 이상)",
                "reason": f"요건과 관련된 재직 경력이 {months // 12}년 {months % 12}개월이에요 (요건 {years}년 이상).",
                "shortfall": "신입" if total < 12 else f"경력 {months // 12}년",
                "career_months": months,
                "quotes": [],
            }
        )
    return result.model_copy(update={"career_months": months})


def _employment_months(periods: Sequence[Period], numbers: Sequence[int], today: date) -> int:
    """고른 기간 가운데 재직(EMPLOYMENT) 기간의 합. 겹치는 기간은 한 번만 세고, 시작 달과 끝 달을 모두 센다."""
    current = today.year * 12 + today.month - 1
    spans = []
    for number in numbers:
        period = periods[number - 1]
        begin = month_index(period.start)
        finish = month_index(period.end) if period.end else current
        if period.kind == EMPLOYMENT and begin is not None and finish is not None and finish >= begin:
            spans.append((begin, finish + 1))
    total, reach = 0, -1
    for begin, finish in sorted(spans):
        if finish <= reach:
            continue
        total += finish - max(begin, reach)
        reach = finish
    return total


def career_block(periods: Sequence[Period]) -> str:
    """판정 프롬프트의 번호 붙은 경력표. 모델은 번호로 답한다 (career_periods)."""
    return "# 경력표 (코드가 계산한 개월 수, 번호로 답한다)\n" + data_block("career", numbered_career_table(periods))


def graduation_block(criteria: Sequence[Criterion], evidence: Evidence) -> list[str]:
    """학력을 묻는 항목이 있을 때만, 공고가 졸업 예정자를 받는지 알려 준다. 받는지는 코드가 공고 글에서 찾는다."""
    if not any(asks_degree(criterion) for criterion in criteria):
        return []
    accepted = "받는다고 적혀 있다" if evidence.accepts_expected_graduates else "받는다는 말이 없다"
    level = "MET" if evidence.accepts_expected_graduates else "UNKNOWN"
    return [
        f"# 졸업 예정자\n공고에 졸업 예정자를 {accepted}. 학력 항목에서 졸업 예정인 지원자는 {level}으로 판정한다. "
        f"오늘은 {evidence.today.isoformat()}이다."
    ]


def numbered_career_table(periods: Sequence[Period]) -> str:
    if not periods:
        return "(서류에서 찾은 근무 기간이 없음)"
    return "\n".join(
        f"{number}. {period.company} · {period.role or '역할 미기재'} · {period.kind} · "
        f"{period.start} ~ {period.end or '현재'} · {period.months}개월"
        for number, period in enumerate(periods, start=1)
    )


def _base(criterion: Criterion) -> CriterionResult:
    return CriterionResult(
        criterion_id=criterion.criterion_id,
        category=criterion.category,
        text=criterion.text,
        important=criterion.important,
        criterion_type=criterion.criterion_type,
        verdict=Verdict.UNKNOWN,
        reason="",
    )


def _unknown(result: CriterionResult, reason: str, label: str | None = None) -> CriterionResult:
    """확인 필요로 둔다. 모델이 다른 판정으로 쓴 요약은 맞지 않으니 모델이 확인 필요로 답했을 때만 남긴다."""
    shortfall = None
    if result.category == CriterionCategory.QUALIFICATION:
        shortfall = label or unknown_label(result.text)
    brief = result.brief if result.verdict == Verdict.UNKNOWN else ""
    return result.model_copy(
        update={
            "verdict": Verdict.UNKNOWN,
            "reason": reason,
            "shortfall": shortfall,
            "metric": "",
            "no_record": False,
            "brief": brief,
        }
    )


def _done_without_partial_rule(
    criterion: Criterion, verdict: CriterionVerdict, counted: Sequence[RequirementPart], missing: Sequence[str]
) -> bool:
    """부분 충족 문장이 없는 줄에 온 부분 충족 답이, 한 일이 확인된 답인가 (나란한 일의 하나거나 비경력이다)."""
    if criterion.criterion_type == CriterionType.CONDITION or criterion.evaluation_rules.partial:
        return False
    if counted:
        return one_is_enough(criterion, counted) or all(item.found for item in counted)
    if verdict.satisfied_parts and lists_works(criterion):
        return True
    outside = any(source.kind.strip().upper() == NON_CAREER for source in verdict.sources)
    return outside and not missing and not verdict.unknown_parts


def _unclear(
    base: CriterionResult,
    verdict: CriterionVerdict,
    found: Sequence[str],
    unclear: Sequence[str],
    quotes: list[Quote],
) -> CriterionResult:
    """한 일은 있는데 도구나 규모가 분명하지 않은 확인 필요."""
    names = ", ".join(unclear)
    result = base.model_copy(
        update={
            "brief": f"{', '.join(found)} 확인, {names} 확인 필요",
            "satisfied_parts": list(found),
            "unknown_parts": list(unclear),
            "quotes": quotes,
            "sources": verdict.sources,
        }
    )
    return _unknown(result, f"한 일은 확인되지만 '{names}'에 해당하는지 서류에 분명하지 않아요.")


def _expects_graduation(criterion: Criterion, verdict: CriterionVerdict, evidence: Evidence) -> bool:
    """졸업 예정만 확인된 학력 줄인데 공고에 받는다는 말이 없는가. 다른 졸업 기록도 있으면 아니다."""
    if evidence.accepts_expected_graduates or not asks_degree(criterion):
        return False
    schools = [sentence for sentence in verdict.evidence if "졸업" in sentence]
    return bool(schools) and all(expects_graduation(sentence) for sentence in schools)


# 비교 기준이 드러난 표현: 수치 바로 뒤 '에서' · '부터' ('38초에서'), 화살표, '대비', '기준'.
# 장소를 뜻하는 '에서'('뷰티픽'에서 ~ 300% 개선)는 기준이 아니다.
BASELINE = re.compile(r"\d[\d,.]*\s*[^\s\d]{0,6}\s*(?:에서|부터)|→|->|대비|기준")


def baseless_number(text: str) -> bool:
    """기준값 없는 수치인가: 숫자가 모두 %나 배로 크기만 말하고 전후 값 · 비교 기준이 없다 ('300% 개선, 5배 향상')."""
    units = re.findall(r"\d[\d,.]*\s*(%|배)?", text)
    return bool(units) and all(units) and not BASELINE.search(text)


def _line_quote(name: str, document: ApplicantDocument) -> Quote | None:
    for line in document.text.splitlines():
        if _compact(name) in _compact(line):
            return locate(line, [document])
    return None


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()
