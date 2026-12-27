"""근거가 나온 곳으로 가르는 부분 충족. 경력을 뽑는 공고에서, 그 일을 한 근거가 회사 일이 아닌 곳(부트캠프, 교육 과정,
개인 프로젝트, 독학, 오픈소스)에서만 나오면 충족을 부분 충족으로 바꾼다. 신입도 뽑는 공고에서는 '실무 경험'을 묻는 줄만
그렇게 본다. 모델을 부르지 않는다.

모델은 판정하면서 그 일을 한 곳(WorkSource)만 적고 부분 충족을 고르지 않는다. 얼마나 잘했는지가 아니라 글에서 확인되는
사실로 가르려는 것이다. 코드가 하는 것:
- 비경력이라는 말이 적힌 원문(clue)이 서류에 있을 때만 비경력으로 받는다. 분명하지 않은 곳이 하나라도 있으면 충족이다.
- 경력표와 경력 카드의 회사에서 한 일이면 모델 답과 관계없이 회사 일이다. 인턴, 외주, 프리랜서도 회사 일이다.
- 조건형(경력 기간, 자격증, 학위)에는 쓰지 않는다. 담당자가 확인한 기준이 부분 충족이나 비경력 근거를 어떻게 볼지
  정했으면 그 문장을 따른다.
검증과 재판정이 끝난 판정에 한 번 적용한다.
"""

import re
from collections.abc import Sequence

from hiremate_ai.agents.analysis.application.extract import WORK_PERIOD_KINDS, locate
from hiremate_ai.agents.analysis.application.judge import asks_career_years
from hiremate_ai.agents.analysis.application.types import (
    NON_CAREER,
    Criterion,
    CriterionResult,
    Fact,
    Period,
    Quote,
)
from hiremate_ai.agents.guardrails import education_term
from hiremate_ai.contract import ApplicantDocument, ApplicationContent, CriterionType, Verdict

# 근거가 나온 곳의 이름을 서류에서 확인하지 못했을 때 쓰는 말
OUTSIDE = "교육, 개인 프로젝트"
PLACE_LENGTH = 30
# '실무 경험', '실무에서 쓴'처럼 회사 일을 묻는 말. '실무진', '실무자'는 사람을 가리킨다
_PRACTICAL = re.compile(r"실무(?![진자])")
# 충족 기준이 비경력 근거를 어떻게 볼지 정한 말
_SOURCE_RULE = re.compile(
    r"(?:개인|사이드|토이|교육)\s*프로젝트|교육\s*(?:과정|기관|프로그램)|부트\s*캠프|독학|오픈\s*소스"
)


def asks_career(career: str) -> bool:
    """경력을 뽑는 공고인가 ('경력', '경력 N년 이상'). 신입이 지원할 수 있거나 비어 있으면 아니다."""
    text = career.strip()
    return text.startswith("경력") and "신입" not in text and "무관" not in text


def settle_sources(
    results: Sequence[CriterionResult],
    criteria: Sequence[Criterion],
    career: str,
    *,
    documents: Sequence[ApplicantDocument],
    facts: Sequence[Fact],
    periods: Sequence[Period],
    content: ApplicationContent | None,
) -> list[CriterionResult]:
    """회사 일을 묻는 줄에서, 비경력 근거뿐인 충족을 부분 충족으로 바꾼다. 다른 판정은 그대로 둔다."""
    split = {
        criterion.criterion_id
        for criterion in criteria
        if (asks_career(career) or _PRACTICAL.search(criterion.text)) and _splits_by_source(criterion)
    }
    companies = _companies(periods, content)
    return [
        _partial(result, documents)
        if result.criterion_id in split
        and result.verdict == Verdict.MET
        and _outside_only(result, companies, documents, facts)
        else result
        for result in results
    ]


def _splits_by_source(criterion: Criterion) -> bool:
    rules = criterion.evaluation_rules
    return not (
        criterion.criterion_type == CriterionType.CONDITION
        or criterion.certificates
        or asks_career_years(criterion)
        or rules.partial
        # 공고 줄에 원래 있던 말은 담당자가 정한 규칙이 아니다
        or _SOURCE_RULE.search(rules.met.replace(criterion.text, ""))
    )


def _outside_only(
    result: CriterionResult, companies: Sequence[str], documents: Sequence[ApplicantDocument], facts: Sequence[Fact]
) -> bool:
    """그 일을 한 곳이 모두 비경력이라고 서류에 적혀 있는가."""
    if not result.sources or any(_at_company(quote, companies, facts) for quote in result.quotes):
        return False
    return all(
        source.kind.strip().upper() == NON_CAREER
        and locate(source.clue, documents) is not None
        and not _names_company(f"{source.place} {source.clue}", companies)
        for source in result.sources
    )


def _companies(periods: Sequence[Period], content: ApplicationContent | None) -> list[str]:
    """다닌 회사 이름과, 소속이 그 회사인 프로젝트 카드 이름. 인턴이나 프리랜서로 일한 곳도 넣는다."""
    names = [period.company for period in periods if period.kind in WORK_PERIOD_KINDS]
    if content is not None:
        names += [career.company for career in content.careers]
    companies = [key for name in names if len(key := _key(name)) >= 2]
    if content is not None:
        companies += [
            key
            for project in content.projects
            if _names_company(project.where or "", companies) and len(key := _key(project.name)) >= 2
        ]
    return list(dict.fromkeys(companies))


def _names_company(text: str, companies: Sequence[str]) -> bool:
    key = _key(text)
    return any(company in key for company in companies)


def _at_company(quote: Quote, companies: Sequence[str], facts: Sequence[Fact]) -> bool:
    """근거 문장이 회사에서 한 일로 뽑은 사실의 문장인가."""
    sentence = _key(quote.sentence)
    return any(
        _names_company(fact.experience, companies)
        and any((other := _key(found.sentence)) in sentence or sentence in other for found in fact.quotes)
        for fact in facts
    )


def _partial(result: CriterionResult, documents: Sequence[ApplicantDocument]) -> CriterionResult:
    written = _key(" ".join(document.text for document in documents))
    places = [
        place
        for source in result.sources
        if 0 < len(place := " ".join(source.place.split())) <= PLACE_LENGTH
        and _key(place) in written
        and not education_term(place)
    ]
    where = ", ".join(dict.fromkeys(places)) or OUTSIDE
    return result.model_copy(
        update={
            "verdict": Verdict.PARTIAL,
            "brief": f"{where}에서 확인, 회사 경력에서는 미확인",
            "reason": f"{result.reason} 근거가 회사 경력이 아닌 곳({where})에서만 나와 부분 충족으로 봤어요.".strip(),
            "satisfied_parts": result.satisfied_parts or [f"{where}에서 한 경험"],
        }
    )


def _key(text: str) -> str:
    return "".join(text.split()).casefold()
