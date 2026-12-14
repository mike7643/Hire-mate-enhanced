"""카드의 '눈여겨볼 점': 검토를 통과한 경험을 같은 일끼리 묶어 핵심 기여 1~2개로 쓴다.

경험 목록은 서류 문장 하나에 하나씩 뽑혀서, 같은 프로젝트의 구현 · 운영 · 성과가 따로 나열되고 성과 수치가 빠지곤 했다.
모델은 묶음의 제목과 한 문장만 쓰고, 근거는 경험 번호로 고른다. 코드는 없는 번호를 근거로 쓴 묶음과
근거에 없는 숫자를 쓴 묶음을 뺀다. 본인이 했는지는 면접에서 가리므로 여기서 따지지 않는다.
묶음이 하나도 남지 않으면 예전처럼 경험 문장을 그대로 쓴다(present.notable_facts).
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from hiremate_ai.agents.analysis.application.judge import baseless_number
from hiremate_ai.agents.analysis.application.types import Fact, Note

HIGHLIGHT_LIMIT = 2
# 눈여겨볼 점 묶기 규칙. 검증(verify)이 주장 검토와 함께 한 번에 묻는다
HIGHLIGHT_RULES = """- 같은 프로젝트 · 같은 서비스의 경험(구현, 운영, 개선, 성과)은 하나로 묶는다.
  서로 다른 일만 따로 둔다.
  같은 프로젝트의 기술 작업을 두 묶음으로 나누지 않는다. 다른 팀 · 사람과 기준을 맞추거나 조율한 경험은 기술 작업과
  같은 프로젝트여도 따로 한 묶음으로 둔다. 회사 업무와 개인 프로젝트처럼 다른 프로젝트 · 환경의 일은 주제가 같아도
  한 묶음으로 합치지 않는다.
- 성과 수치가 있는 경험은 그 수치를 만든 일과 같은 묶음에 넣는다. 수치에는 측정 조건(예: 모의 장애, 테스트 환경,
  동일 부하)과 누가 만든 방법인지(예: 본인이 마련한 절차)를 원문대로 함께 쓴다. 실제 운영 성과처럼 읽히게 쓰지 않는다.
- title은 무엇을 했는지 20자 안팎의 명사구다. 예: '정산 배치 개발 · 성능 개선', '물류팀과 출고 기준 조율'.
- detail은 한 일을 50자 안팎의 한 문장으로 쓴다. 수치는 넣지 않는다. 예: '배치 코드를 작성하고 쿼리를 나눠 처리'.
- metric은 그 묶음의 정량 지표다. 원문 숫자 그대로, 측정 조건과 함께 짧게 쓴다. 예: '처리 시간 40분 → 12분',
  '모의 장애 복구 시간 30분 → 10분'. 성과 수치가 있으면 꼭 쓰고, 없으면 비운다.
- sources는 묶은 경험 번호다 (예: F1, F3). 목록에 없는 번호를 지어내지 않는다.
- 경험 목록에 없는 사실을 더하지 않는다. 팀 성과를 본인 성과로 바꿔 쓰지 않는다. '제가' 같은 1인칭을 쓰지 않고
  '본인이 마련한 절차'처럼 쓴다."""


class Highlight(BaseModel):
    title: str
    detail: str
    metric: str = ""
    sources: list[str] = Field(default=[], description="묶은 경험 번호 (F1, F3)")


def experiences(facts: Sequence[Fact]) -> list[tuple[int, Fact]]:
    """묶을 후보: (사실 번호, 사실). 번호는 facts 안의 위치(1부터)다. 검토를 통과한 경험만 넘긴다.
    하나뿐이면 묶을 것이 없어 비운다."""
    numbered = [(number, fact) for number, fact in enumerate(facts, start=1) if fact.supported]
    return numbered if len(numbered) >= 2 else []


def experience_lines(numbered: Sequence[tuple[int, Fact]]) -> str:
    return "\n".join(f"F{number}. {fact.statement} (근거: {_quote(fact)})" for number, fact in numbered)


def check_highlights(facts: dict[int, Fact], items: Sequence[Highlight]) -> list[Note]:
    """근거 번호가 넘긴 경험을 가리키고, 내용과 지표의 숫자가 모두 근거에 있는 묶음만 남긴다.

    지표에서 빠진 원문의 단서(괄호 속 측정 조건, 다른 효과)는 다시 붙인다.
    """
    notes: list[Note] = []
    for item in items:
        chosen = [facts[number] for number in _numbers(item.sources) if number in facts]
        title, detail, metric = (" ".join(text.split()) for text in (item.title, item.detail, item.metric))
        # 기준값 없는 수치('300% 개선')는 성과로 보이지 않는다 (확인할 점에 주의 표시로 따로 보인다)
        if baseless_number(metric):
            metric = ""
        if not chosen or not title or not detail:
            continue
        grounds = _compact(" ".join(f"{fact.statement} {_quote(fact)}" for fact in chosen))
        if any(number not in grounds for number in re.findall(r"\d+(?:\.\d+)?", f"{detail} {metric}")):
            continue
        metric = _with_conditions(metric, chosen)
        # 묶은 경험이 나온 서류를 모두 출처로 남긴다 (성과 수치가 다른 서류에 있을 수 있다)
        labels = dict.fromkeys(quote.document.label for fact in chosen for quote in fact.quotes)
        source = ", ".join(labels) or "제출 서류"
        text = f"{title} — {detail.rstrip('. ')}" + (f". {metric}" if metric else "")
        notes.append(Note(text=text, source=source, title=title, detail=detail, metric=metric))
    return notes[:HIGHLIGHT_LIMIT]


# 측정 조건 · 다른 효과를 밝힌 괄호 단서
_CONDITION = re.compile(r"\(([^()]*(?:포함|섞|영향|기준|환경|테스트|로컬|모의|당시|측정|부하|가정)[^()]*)\)")


def _with_conditions(metric: str, chosen: Sequence[Fact]) -> str:
    """지표가 나온 원문 문장의 괄호 단서가 지표에 없으면 붙인다 (예: '38초 → 21초' + '(보상 개편 효과 포함)')."""
    if not metric:
        return metric
    numbers = re.findall(r"\d+(?:\.\d+)?", metric)
    for fact in chosen:
        for quote in fact.quotes:
            sentence = " ".join(quote.sentence.split())
            if not numbers or not all(number in sentence for number in numbers):
                continue
            missing = [group for group in _CONDITION.findall(sentence) if _compact(group) not in _compact(metric)]
            if missing:
                return f"{metric} ({'; '.join(missing)})"
    return metric


def _numbers(sources: Sequence[str]) -> list[int]:
    return [int(match.group(1)) for source in sources if (match := re.fullmatch(r"\s*F(\d+)\s*", source.upper()))]


def _quote(fact: Fact) -> str:
    return fact.quotes[0].sentence if fact.quotes else ""


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)
