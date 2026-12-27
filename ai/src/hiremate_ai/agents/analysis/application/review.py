"""주장이 원문 근거로 뒷받침되는지 모델이 한 번에 검토한다 (graph의 verify 노드가 부른다).

생성과 검토의 입력을 나눈다. 검토는 새 사실 · 새 판정을 만들지 않고, 과장이나 근거 없음만 짚는다. 주장은 세 가지다.
- 눈여겨볼 점 후보 사실 (F1, F2 …): 짚은 사실은 카드에서 뺀다 (apply_to_facts).
- 평가 항목의 충족 · 부분 충족 판정 (Q-01, P-01 …): 근거 문장과 그 문단을 맥락으로, 판정 기준 문장에 해당하는지 본다.
  근거가 받쳐 주지 않으면 확인 필요로, 복합 경험형(담당자가 일부 인정을 정한 줄) 충족이 과장이면 부분 충족으로 낮춘다
  (judge.apply_verification).
- 성과 장부의 성과 (R1, R2 …): 서류에 적은 조치 뒤에 좋아진 측정값인지 성과마다 한 번 본다. 아니면 장부에서 뺀다
  (achievements.apply_achievement_reviews). 항목마다 따로 보지 않아 같은 성과가 항목마다 다르게 다뤄지지 않는다.
근거 문장이 원문에 있는지는 코드가 인용으로 확인하고, 검토 모델은 의미상 받쳐 주는지만 본다.
판정을 바꾸는 쪽은 낮추는 방향뿐이다 (검토가 판정을 올리지 않는다).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from hiremate_ai.agents.analysis.application.ask import ask
from hiremate_ai.agents.analysis.application.judge_rules import EVIDENCE_RULES
from hiremate_ai.agents.analysis.application.types import (
    Fact,
    Quote,
)
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

# 주장 검토 규칙. 검증(verify)이 눈여겨볼 점 묶기와 함께 묻고, Root의 서류 검토(review_claims)도 쓴다.
# 근거 인정표는 항목 판정(judge_rules)과 같은 글이라 판정과 검증의 기준이 같다
REVIEW_RULES = f"""### 검토 순서
주장마다 1번부터 차례로 한다.
1. 주장의 근거 문장과 맥락을 읽는다. 맥락은 근거 문장이 나온 문단이고, 근거와 맥락은 똑같이 본다.
2. 주장에 판정 기준이 있으면 그 기준 문장에 적힌 조건만 본다. 근거가 되는지는 인정표로 정한다.
3. 검토표를 위에서부터 보고 처음 맞는 줄을 고른다.
본인과 팀 가운데 누가 했는지, 어디서 했는지, 얼마나 자세히 적었는지는 검토를 바꾸지 않는다.

### 인정표
{EVIDENCE_RULES}

### 검토표
| 근거와 맥락에 적힌 것 | 검토 |
|---|---|
| 주장의 일이 인정되고 기준의 도구, 대상, 규모도 맞는다. 나란한 일은 하나만 있어도 된다 | SUPPORTED |
| 주장보다 약한 일만 있다 (참여를 주도로, 일부를 전부로 본 경우) | OVERSTATED |
| 주장을 받쳐 주는 말이 없다 | UNSUPPORTED |

### 헷갈리는 경우
| 상황 | 검토 |
|---|---|
| 기준이 설계를 묻는데 구현했다는 말만 있거나 다른 대상을 설계했다 | UNSUPPORTED |
| 기준이 태도를 묻는데 스스로 평가한 말만 있다 | UNSUPPORTED |
| 성과 주장(R1 …)의 수치가 적힌 조치 뒤에 좋아진 측정값이다. 여러 조치나 팀, 업체와 함께 낸 결과도 같다 | SUPPORTED |
| 성과 주장의 수치가 나빠진 값, 체감이나 추정, 조치 밖의 효과가 섞인 값, 운영이나 팀 규모, 설정값이다 | UNSUPPORTED |

### 출력 칸
- reason: SUPPORTED가 아니면 기준 문장의 어느 부분이 근거와 맥락에 없는지, 또는 어느 문장과 어긋나는지 쓴다.
- brief: OVERSTATED일 때만 40자 안팎으로, 확인된 부분과 빠진 부분을 명사형으로 쓴다."""

REVIEW_SYSTEM = f"""너는 다른 판정이 원문 근거로 뒷받침되는지 검토한다. 새 판정을 만들지 않는다.
주장에 적힌 맥락 C번호는 공통 맥락 목록에서 찾아 함께 본다.

{REVIEW_RULES}

{UNTRUSTED_RULE}"""

type Verdict = Literal["SUPPORTED", "OVERSTATED", "UNSUPPORTED"]


class ClaimReview(BaseModel):
    """주장 하나의 검토. 모델이 칸 순서대로 쓰므로 이유를 검토 결과보다 먼저 둔다."""

    id: str = Field(description="검토한 주장의 id (예: F4)")
    reason: str = ""
    verdict: Literal["SUPPORTED", "OVERSTATED", "UNSUPPORTED"]
    brief: str = Field(default="", description="OVERSTATED일 때 카드 요약 한 줄. 그 밖에는 비운다")


class ReviewJudgement(BaseModel):
    reviews: list[ClaimReview]


@dataclass(frozen=True)
class Claim:
    id: str
    claim: str
    quotes: Sequence[Quote]
    context: str = ""  # 근거 문장이 나온 문단. 판정 검증에만 넘긴다
    context_parts: tuple[str, ...] = ()  # 여러 주장에 같은 문단이 있으면 한 번만 보낸다


async def review_claims(llm: LlmClient, claims: Sequence[Claim]) -> dict[str, ClaimReview]:
    """주장들을 한 번에 검토한다. 주장이 없으면 모델을 부르지 않는다. 답에서 빠진 주장은 결과에 없다."""
    if not claims:
        return {}
    user = f"{data_block('claims', claim_lines(claims))}\n\n주장마다 근거가 받쳐 주는지 검토해 줘."
    answer = await ask(llm, ReviewJudgement, system=REVIEW_SYSTEM, user=user)
    ids = {claim.id for claim in claims}
    return {review.id: review for review in answer.reviews if review.id in ids}


def claim_lines(claims: Sequence[Claim]) -> str:
    contexts: dict[str, str] = {}
    lines: list[str] = []
    for claim in claims:
        parts = claim.context_parts or ((claim.context,) if claim.context else ())
        refs = []
        for part in parts:
            if part not in contexts:
                contexts[part] = f"C{len(contexts) + 1}"
            refs.append(f"맥락 {contexts[part]}")
        lines.append(
            f"{claim.id}. 주장: {claim.claim}\n   근거: "
            + " / ".join(quote.sentence for quote in claim.quotes)
            + (f"\n   {', '.join(refs)}" if refs else "")
        )
    if contexts:
        lines.append("\n# 공통 맥락\n" + "\n".join(f"{ref}: {text}" for text, ref in contexts.items()))
    return "\n".join(lines)


def fact_claims(facts: Sequence[Fact], numbers: Sequence[int] | None = None) -> list[Claim]:
    """사실 주장 (F1 …). numbers를 주면 그 번호를 쓴다 (사실 목록 전체의 위치로 번호를 맞출 때)."""
    chosen = numbers if numbers is not None else range(1, len(facts) + 1)
    return [Claim(f"F{number}", fact.statement, fact.quotes) for number, fact in zip(chosen, facts, strict=True)]


def apply_to_facts(facts: Sequence[Fact], reviews: dict[str, ClaimReview]) -> list[Fact]:
    return [
        fact.model_copy(update={"supported": False})
        if (review := reviews.get(f"F{index}")) and review.verdict != "SUPPORTED"
        else fact
        for index, fact in enumerate(facts, start=1)
    ]
