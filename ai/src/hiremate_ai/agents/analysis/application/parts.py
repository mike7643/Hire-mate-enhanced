"""공고 한 줄이 요구하는 부분을 세는 규칙. 모델이 부분마다 확인됐는지 적으면, 어떤 부분이 빠져도 충족인지 코드가 정한다.

- 나란히 적은 일(TASK)은 하나만 확인돼도 충족이다. 'A하고 B한'도 나란한 일이다.
- 'A해 B한'의 앞일(STEP)은 확인되지 않아도 되고, 앞일만 확인되면 충족이 아니다.
- 도구 이름(TOOL)과 규모(SCALE)는 꼭 있어야 한다. 한 일은 있는데 분명하지 않으면 확인 필요, 다른 도구로 했다고
  적혔으면 충족이 아니다. 그 밖의 꾸미는 말(MODIFIER)도 꼭 맞아야 한다.
- 경력 연수, 학위, 자격증(CONDITION)은 경험과 한 줄에 있어도 꼭 맞아야 한다.
- 담당자가 확인한 기준 문장이 부분 충족이나 모두 요구를 정했으면 그 문장을 따른다.
모델이 종류를 잘못 적을 수 있어 규모, 조건, 앞일은 공고 줄과 부분의 글로도 알아본다.
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from hiremate_ai.agents.analysis.application.types import Criterion
from hiremate_ai.contract import CriterionType

TASK, STEP, TOOL, MODIFIER, SCALE, CONDITION = "TASK", "STEP", "TOOL", "MODIFIER", "SCALE", "CONDITION"

# 충족 기준이 하나만 요구한다는 말과, 여럿을 함께 요구한다는 말
_ONE_OF = re.compile(r"(?:중|가운데)\s*(?:하나|한\s*가지)|어느\s*하나")
_EITHER = re.compile(rf"거나|또는|혹은|{_ONE_OF.pattern}")
_ALL = re.compile(r"하고|했고|이고|모두|함께|그리고")
# 공고 줄에 일을 나란히 적은 표시 (\u00b7은 가운뎃점)
_LISTED = re.compile(r"[,/\u00b7]|및|[와과]\s|하고|하며|거나|또는|혹은|그리고")
_SCALE = re.compile(r"대용량|대규모|대량|고부하|고트래픽")
# 부분 전체가 연수, 학위, 자격증인 것 ('자격증 발급 시스템 개발' 같은 일은 아니다)
_YEARS = re.compile(r"\d+\s*년")
_DEGREE = re.compile(r"학사|석사|박사|학위|학력|졸업|대졸")
_HELD = r"(?:\s*(?:이상|보유|소지|취득|학위|졸업|자격증?|자))*\s*$"
_CONDITION = re.compile(
    rf"(?:\d+\s*년|학사|석사|박사|학위|졸업|대졸|자격증){_HELD}|기사\s*(?:보유|소지|취득|자격){_HELD}"
)
# 'A해 B한'의 이음말. '이해', '피해' 같은 이름씨와 '통해', '활용해'처럼 꾸미는 말은 앞일이 아니다
_THEN = re.compile(r"(?<![이피오손통위대의관비])(?<!활용)(?<!사용)(?<!이용)(?<!기반)(?<!적용)(?:해서?|하여)\s+")
_WORD = re.compile(r"[가-힣A-Za-z0-9]{2,}")
# 회사에서 했는지만 말하는 부분 ('실무', '회사 경력 근거' 등)
_CAREER_WORD = re.compile(r"회사|직장|현업|실무|경력")
_CAREER_FILLER = re.compile(r"회사|직장|현업|실무|경력|경험|근거|기록|업무|환경|수행|에서|의|한|\s")


class RequirementPart(BaseModel):
    part: str = Field(description="항목을 나눈 부분 하나")
    # 목록 밖의 값이 와도 분석이 실패하지 않게 글로 받는다
    kind: str = Field(default=TASK, description="TASK, STEP, TOOL, MODIFIER, SCALE, CONDITION 가운데 하나")
    found: bool = Field(description="인정한 근거가 있는가")
    differs: bool = Field(default=False, description="다른 도구로 했다고 적혀 있는가 (TOOL만)")


def part_name(item: RequirementPart) -> str:
    return " ".join(item.part.split())


def asks_degree(criterion: Criterion) -> bool:
    """학위나 졸업을 묻고, 다른 것으로 대신할 수 있다고 적지 않은 줄인가."""
    return bool(_DEGREE.search(criterion.text)) and not _EITHER.search(criterion.text)


def asks_scale(criterion: Criterion) -> bool:
    """규모를 나타내는 말(대용량 등)이 있는 줄인가."""
    return bool(_SCALE.search(criterion.text))


def asks_condition(criterion: Criterion) -> bool:
    """경력 연수, 학위, 자격증이 적힌 줄인가."""
    text = criterion.text
    return bool(_YEARS.search(text) or _DEGREE.search(text) or "자격증" in text or "기사" in text)


def counted_parts(
    criterion: Criterion, parts: Sequence[RequirementPart], *, years_by_code: bool
) -> list[RequirementPart]:
    """충족을 정할 때 셀 부분. 조건형이거나 나누지 않은 줄은 세지 않는다. 회사에서 했는지는 sources가, 경력 연수는
    경력표가 가르므로 뺀다."""
    if criterion.criterion_type == CriterionType.CONDITION or len(parts) < 2:
        return []
    return [
        item
        for item in parts
        if not (years_by_code and _YEARS.search(item.part)) and not only_career(criterion, item.part)
    ]


def only_career(criterion: Criterion, part: str) -> bool:
    """회사에서 했는지만 말하는 부분인가. 담당자가 부분 충족 문장을 두었거나 충족 기준에 회사 일이라고 따로 적은 줄은
    그 문장으로 가르므로 아니다."""
    rules = criterion.evaluation_rules
    if (
        criterion.criterion_type == CriterionType.CONDITION
        or rules.partial
        or _CAREER_WORD.search(rules.met.replace(criterion.text, ""))
    ):
        return False
    return bool(_CAREER_WORD.search(part)) and not _CAREER_FILLER.sub("", part)


def one_is_enough(criterion: Criterion, parts: Sequence[RequirementPart]) -> bool:
    """확인되지 않은 부분이 있어도 충족인가."""
    roles = [(_role(criterion, item), item.found) for item in parts]
    if demands_all(criterion) or any(not found and role not in (TASK, STEP) for role, found in roles):
        return False
    if (TASK, True) not in roles:
        return False
    return (TASK, False) not in roles or lists_works(criterion)


def lists_works(criterion: Criterion) -> bool:
    """여러 일 가운데 하나만 했어도 되는 줄인가. 'A해 B한'이면 뒤의 B에 나란히 적은 일만 본다."""
    rules = criterion.evaluation_rules
    if demands_all(criterion):
        return False
    if _EITHER.search(rules.met.replace(criterion.text, "")):
        return True
    return not rules.partial and bool(_LISTED.search(_split(criterion.text)[1]))


def demands_all(criterion: Criterion) -> bool:
    """확인한 충족 기준이 여러 일을 모두 요구한다고 적었는가 (예: '설계하고 구현했다', '모두 했다'). 공고 줄을 그대로
    옮긴 부분은 보지 않는다. '하나'라고 분명히 적었으면 함께 요구하는 말이 섞여도 아니다."""
    met = criterion.evaluation_rules.met.replace(criterion.text, "")
    return bool(_ALL.search(met)) and not _ONE_OF.search(met)


def unclear_parts(criterion: Criterion, parts: Sequence[RequirementPart]) -> list[RequirementPart]:
    """한 일은 확인됐는데 분명하지 않은 도구나 규모. 나머지 부분이 충족이 아니면 없다. 담당자가 부분 충족 문장을 둔 줄은
    그 문장으로 가른다."""
    if criterion.criterion_type == CriterionType.CONDITION or criterion.evaluation_rules.partial:
        return []
    unclear = [
        item
        for item in parts
        if not item.found and ((role := _role(criterion, item)) == SCALE or (role == TOOL and not item.differs))
    ]
    rest = [item for item in parts if item not in unclear]
    if not any(item.found for item in rest):
        return []
    return unclear if all(item.found for item in rest) or one_is_enough(criterion, rest) else []


def _role(criterion: Criterion, item: RequirementPart) -> str:
    kind = item.kind.strip().upper()
    if _SCALE.search(item.part):
        return SCALE
    if _CONDITION.search(item.part):
        return CONDITION
    if kind == TASK:
        before, after = _split(criterion.text)
        words = _WORD.findall(item.part)
        if before and any(word in before for word in words) and not any(word in after for word in words):
            return STEP
    return kind if kind in (TASK, STEP, TOOL, MODIFIER, SCALE, CONDITION) else TASK


def _split(text: str) -> tuple[str, str]:
    """'A해 B한' 줄을 앞일과 뒷일로 나눈다. 이음말이 없으면 앞일은 비어 있다."""
    joints = list(_THEN.finditer(text))
    return (text[: joints[-1].start()], text[joints[-1].end() :]) if joints else ("", text)
