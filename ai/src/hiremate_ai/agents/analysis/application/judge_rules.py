"""항목 판정 프롬프트. 지원자 종합 판정(assess)과 재판정(judge.recheck_criteria)이 같은 글을 쓴다.

모든 항목에 쓰는 공통 규칙(JUDGE_RULES)에, 이번 항목에 필요한 규칙만 더한다(judge_rules). 근거 인정표(EVIDENCE_RULES)는
검증(review)도 같이 써서 판정과 검증의 기준이 어긋나지 않는다. 코드가 정하는 것(무엇이 빠져도 충족인지, 비경력 근거의
부분 충족, 경력 개월 수, 자격증 보유)은 모델에게 묻지 않고, 모델은 부분마다 확인됐는지와 일한 곳만 적는다.

출력 칸 설명은 프롬프트에 둔다. 스키마의 description은 요청에 실리지만, Ollama의 json_schema 방식은 스키마를 출력
문법으로만 쓰고 모델에게 보여 주지 않는다.
"""

import re
from collections.abc import Callable, Sequence

from hiremate_ai.agents.analysis.application.parts import asks_condition, asks_scale
from hiremate_ai.agents.analysis.application.types import Criterion
from hiremate_ai.contract import CriterionType

# 서류에 적힌 것 → 근거로 인정하는지. 판정과 검증이 같은 표를 쓴다
EVIDENCE_RULES = """| 서류에 적힌 것 | 처리 |
|---|---|
| 물은 대상을 만들거나 바꾸거나 정했다 | 인정 |
| 자세한 내용 없이 했다고만 적은 한 줄 | 인정 |
| '정산 담당', '행사 운영 지원'처럼 맡았다는 말만 있고 무엇을 했는지 없다 | 불인정. 흔적으로만 본다 |
| 여러 일로 읽혀 항목이 묻는 일인지 분명하지 않은 말 | 불인정. 흔적으로만 본다 |
| 표현은 다르지만 같은 일 | 인정 |
| 그 부분이 있어야만 할 수 있는 일 (예: PR 리뷰를 받았다 → Git) | 그 부분까지 인정 |
| 이해나 능력이 드러난 실제 작업 | 이해나 능력을 물으면 인정 |
| 있는 것을 쓰거나 살펴보기만 했다 | 사용이나 활용을 물을 때만 인정 |
| 결과만 있거나 낱말만 겹친다 | 불인정 |
| 회사나 서비스 소개, 계획이나 배우는 중이라는 말, 이름만 적은 기술 목록, 자격증 이름 | 불인정 |"""

JUDGE_RULES = f"""### 목표
항목은 공고 한 줄이다. 그 줄에 적힌 일을 실제로 했는지 서류에서 찾아 판정한다. 항목에 적힌 조건만 본다. 얼마나 자세히
적었는지, 어디서 했는지, 본인과 팀 가운데 누가 했는지는 판정을 바꾸지 않는다. 담당자가 쓴 기준 문장(충족, 부분 충족,
미충족)이 아래 규칙과 다르면 기준 문장대로 판정한다.

### 판정 순서
항목마다 1번부터 차례로 한다.
1. 나눈다. 항목을 부분으로 나누고 종류를 정한다.

| 종류 | 뜻 |
|---|---|
| TASK | 나란한 일. 쉼표, 빗금, 가운뎃점, '와/과', '및', 'A하고 B한'으로 이은 일을 하나씩 나눈다 |
| STEP | 'A해 B한', 'A해서 B한'의 앞일 A. 뒷일 B는 TASK다 |
| TOOL | 기술이나 도구 이름. 'A, B 등'과 'A 또는 B'는 묶어서 한 부분이다 |
| MODIFIER | 일의 대상을 좁히는 말 |

2. 찾는다. 이력서, 자기소개서, 포트폴리오 전체에서 한 일을 적은 문장을 찾는다. facts로 먼저 찾고 서류 원문으로
   확인한다. 같은 경험의 행동, 결과, 조건은 문장이 나뉘어 있어도 함께 보고, 다른 프로젝트의 일은 따로 본다.
   맞는 경험이 여럿이면 가장 잘 맞는 것을 쓴다.
3. 가른다. 찾은 문장이 근거인지 인정표로 정한다.
4. 확인한다. 인정한 근거가 있는 부분은 found를 true로 쓴다. false로 쓸 부분은 서류 전체에서 한 번 더 찾는다.
5. 고른다. 판정표를 위에서부터 보고 처음 맞는 줄의 판정을 쓴다.

### 인정표
{EVIDENCE_RULES}

### 판정표
| 조건 | 판정 |
|---|---|
| TASK가 하나라도 확인됐고, TASK와 STEP이 아닌 부분은 모두 확인됐다 | MET |
| 하지 않았다고 적혀 있거나, 항목과 다른 도구나 대상으로 했다고 적혀 있다 | NOT_MET |
| 항목의 일을 한 흔적은 있는데 무엇을 했는지, 도구, 대상, 범위가 분명하지 않거나 문서끼리 다르다 | UNKNOWN |
| 항목의 일을 한 흔적이 없다. 같은 분야의 다른 일만 있어도 여기다 | NO_RECORD |

### 헷갈리는 경우
| 상황 | 처리 |
|---|---|
| 장애나 고객 문제 같은 상황이었는지 애매하다 | 적힌 행동으로 판정하고 애매한 점을 brief에 쓴다 |
| 기준 문장이 정하지 않은 값에 따라 판정이 갈린다 | UNKNOWN으로 두고 그 점을 setting_note에 쓴다 |

### 출력 칸 (이 순서로 쓴다)
- criterion_id: 요청의 번호에서 대괄호를 뺀 글.
- evidence: 인정한 근거 문장. 원문 글자 그대로 옮기고 확인한 부분마다 하나 이상 쓴다. UNKNOWN과 NO_RECORD는 판단에 쓴
  흔적 문장을 쓴다.
- sources: 항목의 일을 한 곳. 서류 전체에서 찾아 모두 쓰고, 회사에서도 했으면 회사를 꼭 넣는다. place는 서류에 적힌
  이름이다. kind는 CAREER(재직, 인턴, 외주, 프리랜서), NON_CAREER(부트캠프, 교육 과정, 학교 수업, 동아리, 공모전, 개인
  프로젝트, 독학, 오픈소스), UNKNOWN(어디서 했는지 적혀 있지 않음)이다. clue는 NON_CAREER라고 적힌 원문 글이다.
- parts: 1번에서 나눈 부분과 found. 다른 도구로 했다고 적힌 TOOL은 differs를 true로 쓴다.
- reason: 판정한 이유 한 문장.
- verdict: 판정표에서 고른 판정.
- brief: 40자 안팎의 판정 요약. 확인된 것과 확인되지 않은 것을 명사형으로 쓰고 수치의 조건은 그대로 남긴다. UNKNOWN은
  '확인 필요', NO_RECORD는 '서류에 기재되지 않음'으로 끝낸다.
- unknown_parts: UNKNOWN일 때 지원자에게 확인할 것.
- shortfall: 자격요건이 NOT_MET일 때 확인되지 않은 것을 12자 안으로."""

# 항목에 있을 때만 더하는 규칙
PARTIAL_RULES = """### 부분 충족 기준이 있는 항목
- 판정표에서 MET 다음 줄에 이 줄을 넣어 본다: 부분 충족 기준 문장에 해당한다 → PARTIAL.
- 기준 문장이 확인되는 부분과 빠진 부분을 정했으면 그 조합일 때만 PARTIAL이다.
- satisfied_parts에 확인된 부분, unsatisfied_parts에 빠진 부분을 쓴다."""
DESIGN_RULES = """### 설계를 묻는 항목
| 서류에 적힌 것 | 처리 |
|---|---|
| 항목이 물은 바로 그 대상을 설계했거나 그 구조, 방식, 항목을 정했다 | 인정. 설계서는 없어도 된다 |
| 구현하거나 개발했다는 말만 있다 | 설계는 불인정 |
| 그 대상의 일부 동작이나, 그 대상을 포함한 더 큰 것을 설계했다 | 불인정 |"""
SCALE_RULES = """### 규모를 묻는 항목
- 대용량, 대규모 같은 말은 종류가 SCALE인 부분으로 나눈다.
- 큰 규모였다는 말이나 수치가 적혀 있으면 확인된 것이다. 수치는 원문대로 brief에 쓴다.
- 한 일은 있는데 규모가 보이지 않으면 UNKNOWN이다."""
CONDITION_RULES = """### 경력 연수, 학위, 자격증이 있는 항목
- 이 조건은 종류가 CONDITION인 부분으로 나눈다. 나란한 일에 넣지 않고 꼭 확인돼야 MET이다."""
CAREER_RULES = """### 경력 기간을 묻는 항목
- career_periods에 항목의 직무와 기술에 맞는 재직 기간을 경력표 번호로 쓴다.
- 기간이 충분한지는 코드가 센다. 직무와 기술이 맞으면 기간이 모자라도 MET으로 쓴다."""
ATTITUDE_RULES = """### 태도를 묻는 항목
- 소통, 책임감 같은 태도는 그 태도가 드러난 실제로 한 일이 있을 때 확인된 것이다.
- 스스로 평가한 말만 있으면 UNKNOWN이다. 인정표보다 이 규칙을 먼저 본다."""

_ATTITUDE = re.compile(
    r"소통|커뮤니케이션|협업|협력|팀워크|리더십|책임감|태도|자세|마인드|성실|적극|능동|주도적|열정|끈기|꼼꼼|배려|존중|도전|호기심|유연"
)


def judge_rules(criteria: Sequence[Criterion], *, asks_career_years: Callable[[Criterion], bool]) -> str:
    """공통 규칙에 이번 항목에 필요한 규칙을 더한 글. 공통 규칙이 늘 앞에 온다."""
    chosen = [
        rules
        for rules, needed in (
            (PARTIAL_RULES, _has_partial),
            (DESIGN_RULES, lambda criterion: "설계" in criterion.text),
            (SCALE_RULES, asks_scale),
            (CONDITION_RULES, asks_condition),
            (CAREER_RULES, asks_career_years),
            (ATTITUDE_RULES, lambda criterion: bool(_ATTITUDE.search(criterion.text))),
        )
        if any(needed(criterion) for criterion in criteria)
    ]
    return "\n\n".join([JUDGE_RULES, *chosen])


def _has_partial(criterion: Criterion) -> bool:
    return criterion.criterion_type == CriterionType.COMPOSITE and bool(criterion.evaluation_rules.partial)
