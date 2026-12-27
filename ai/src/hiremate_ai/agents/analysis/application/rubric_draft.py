"""평가 기준이 없는 공고 문장의 판정 기준 초안.

평가 기준이 저장되지 않은 공고 문장은 원래 '서류에서 ○○을 확인할 수 있다'는 공고 문장 그대로 충족 · 미충족만 판정했다.
그러면 무엇을 보면 충족인지 정의가 없어 해석이 실행마다 갈렸다(추상적인 '이해' 항목, 'A/B 구축' 같은 복합 항목).
그래서 그런 문장마다 모델이 판정 기준 초안(유형, 충족, 미충족)을 한 번 쓰고, 같은 공고의 지원자는 모두
같은 초안으로 판정한다. 초안은 채용마다 저장해 두고(분석 산출물), 담당자가 기준을 정하면 그 기준을 쓴다.
초안을 만들지 못하면 공고 문장 그대로 판정한다 (분석을 실패로 만들지 않는다).
부분 충족 문장은 초안에 쓰지 않는다. 부분 충족은 근거가 나온 곳으로 코드가 가르고(sources), 일부 인정은 담당자만 정한다.
"""

import logging
from collections.abc import Sequence
from typing import Literal, Protocol, runtime_checkable
from uuid import UUID

from pydantic import BaseModel, Field

from hiremate_ai.agents.analysis.application.ask import ask
from hiremate_ai.agents.analysis.application.types import Criterion, EvaluationRules, Note
from hiremate_ai.agents.guardrails import blocked_attribute
from hiremate_ai.contract import (
    CriterionType,
    PostingContent,
    RubricDraftItem,
    RubricDraftLine,
    RubricDrafts,
)
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block
from hiremate_ai.llm.recipe import analysis_recipe, fingerprint

log = logging.getLogger(__name__)

DRAFT_VERSION = "rubric-draft-9"
# 초안이 고른 해석을 담당자 확인으로 붙이는 알림 문구 (화면이 이 문구로 해석 확인 카드를 만든다)
CONFIRM_MARK = " 담당자 확인: "
DRAFT_SYSTEM = f"""너는 채용 공고의 자격요건과 우대사항 문장마다 서류 판정 기준 초안을 쓴다. 지원자를 판정하지 않는다.

# 목표
항목은 공고 문장 하나다. 그 문장에 적힌 일을 실제로 했으면 충족이 되게 쓴다. 문장에 적힌 조건만 쓴다. 되돌리는 절차,
배포 뒤 확인, 성과 수치, 설계 문서처럼 문장에 없는 것은 면접에서 확인한다. 어디서 했는지와 본인과 팀 가운데 누가
했는지도 쓰지 않는다.

# 쓰는 순서
문장마다 1번부터 차례로 한다.
1. criterion_type을 고른다. 경력 기간, 자격증, 학위만 묻는 문장은 CONDITION, 그 밖의 문장은 SINGLE이다.
2. 문장을 나란한 일과 꾸미는 말(도구, 대상, 규모)로 나눈다.
3. 아래 표에서 맞는 줄을 모두 적용해 met를 한 문장으로 쓴다.
4. unmet에 그 일을 하지 않았거나 서류에서 확인되지 않는 경우를 한 문장으로 쓴다.
5. 공고 문장만으로 정할 수 없어 고른 해석이 있으면 confirm에 한 문장으로 쓴다. 없으면 비운다.
   나란한 일은 하나만 했어도 충족으로 정해져 있어 confirm에 묻지 않는다.

# met 쓰는 방법
| 공고 문장에 있는 것 | met에 쓰는 것 |
|---|---|
| 나란한 일 (쉼표, 빗금, 가운뎃점, '와/과', '및', 'A하고 B한') | 하나만 했어도 충족. 'A를 했거나 B를 했다' |
| 'A해 B한', 'A해서 B한' | 뒤의 B를 했다 |
| 도구나 대상 같은 꾸미는 말 | 문장에 적힌 그대로 남긴다. '등'이 붙은 도구는 그 가운데 하나면 된다 |
| 대용량, 대규모 같은 규모 말 | 그 규모가 말이나 수치로 드러난다. 기준 수치는 confirm에도 쓰지 않는다 |
| 경험과 함께 적힌 경력 연수, 학위, 자격증 | 그 조건을 갖췄고, 경험도 했다 |
| 설계 | 문장이 물은 바로 그 대상을 설계했거나 그 구조, 방식, 항목을 정했다 |
| 사용이나 활용 | 그것을 써서 일했다 |
| 그 밖의 일 | 대상을 만들거나 바꾸거나 정했다 |
| 이해나 능력 | 그 이해나 능력이 드러난 실제 작업을 했다. 작업의 예를 함께 쓴다 |
| 소통, 책임감 같은 태도 | 그 태도가 드러난 일을 실제로 했다 |
| 분야나 도메인 경험 | 그 분야에서 채용 직무의 일을 했다. 그 분야의 다른 직무는 아니라고 쓰고 confirm에도 쓴다 |

{UNTRUSTED_RULE}"""


class _Draft(BaseModel):
    number: int = Field(description="문장 번호 (1부터)")
    # 일부 인정(COMPOSITE)과 부분 충족 문장은 담당자만 정하므로 묻지 않는다
    criterion_type: Literal["SINGLE", "CONDITION"]
    met: str = Field(description="충족으로 볼 서류 근거 한 문장")
    unmet: str = Field(description="미충족으로 볼 경우 한 문장")
    confirm: str = Field(default="", description="초안이 고른 해석 가운데 담당자가 확정할 점. 없으면 비운다")


class RubricDraft(BaseModel):
    """공고 문장 → 판정 기준 초안. 저장 · 다시 쓰기 단위다."""

    items: list[_Draft]


@runtime_checkable
class RubricDraftStore(Protocol):
    async def find_rubric_draft(
        self, *, company_id: UUID, recruitment_id: UUID, source_hash: str, recipe_hash: str
    ) -> RubricDraft | None: ...

    async def save_rubric_draft(
        self, draft: RubricDraft, *, company_id: UUID, recruitment_id: UUID, source_hash: str, recipe_hash: str
    ) -> None: ...


# 같은 프로세스에서 같은 공고 문장들의 초안을 다시 쓴다 (저장소가 없을 때도 지원자마다 초안이 달라지지 않게)
_drafts: dict[str, RubricDraft] = {}


def fallback_rules(text: str) -> EvaluationRules:
    """평가 기준이 없는 공고 문장을 그대로 판정할 때의 기준. 초안을 만들지 못했을 때도 쓴다."""
    return EvaluationRules(met=f"서류에서 '{text}'을 확인할 수 있다", unmet=f"서류에서 '{text}'이 확인되지 않는다")


def is_fallback(criterion: Criterion) -> bool:
    return criterion.evaluation_rules == fallback_rules(criterion.text)


async def draft_fallback_rules(
    llm: LlmClient,
    criteria: Sequence[Criterion],
    posting: PostingContent,
    *,
    company_id: UUID | None = None,
    recruitment_id: UUID | None = None,
    store: RubricDraftStore | None = None,
    notes: Sequence[Note] = (),
) -> tuple[tuple[Criterion, ...], tuple[Note, ...]]:
    """평가 기준이 없는 문장에만 초안을 붙인다. 그런 문장이 없으면 모델을 부르지 않는다.

    초안이 고른 해석(confirm)은 그 문장의 '평가 기준 없음' 알림 뒤에 담당자 확인으로 붙여 돌려준다.
    """
    targets = [criterion for criterion in criteria if is_fallback(criterion)]
    if not targets:
        return tuple(criteria), tuple(notes)
    texts = [f"{criterion.category.value}: {criterion.text}" for criterion in targets]
    recipe = analysis_recipe(llm)
    source = fingerprint({"texts": texts, "duties": posting.duties})
    recipe_hash = fingerprint({"version": DRAFT_VERSION, "llm": recipe, "system": DRAFT_SYSTEM})
    key = f"{source}:{recipe_hash}"
    draft = _drafts.get(key)
    can_store = store is not None and company_id is not None and recruitment_id is not None and recipe is not None
    if draft is None and can_store:
        assert store is not None and company_id is not None and recruitment_id is not None
        draft = await store.find_rubric_draft(
            company_id=company_id, recruitment_id=recruitment_id, source_hash=source, recipe_hash=recipe_hash
        )
    if draft is None:
        try:
            draft = await _ask_draft(llm, texts, posting)
        except Exception:  # 초안이 없어도 공고 문장 그대로 판정할 수 있다
            log.warning("판정 기준 초안을 만들지 못해 공고 문장 그대로 판정한다", exc_info=True)
            return tuple(criteria), tuple(notes)
        if can_store:
            assert store is not None and company_id is not None and recruitment_id is not None
            await store.save_rubric_draft(
                draft, company_id=company_id, recruitment_id=recruitment_id, source_hash=source, recipe_hash=recipe_hash
            )
    _drafts[key] = draft
    by_number = {item.number: item for item in draft.items}
    drafted = {criterion.criterion_id: by_number.get(number) for number, criterion in enumerate(targets, start=1)}
    applied = tuple(_apply(criterion, drafted.get(criterion.criterion_id)) for criterion in criteria)
    confirms = {
        criterion.text: item.confirm.strip()
        for criterion in targets
        if (item := drafted.get(criterion.criterion_id)) is not None and item.confirm.strip()
    }
    return applied, tuple(_with_confirm(note, confirms) for note in notes)


async def draft_lines(llm: LlmClient, posting: PostingContent, lines: Sequence[RubricDraftLine]) -> RubricDrafts:
    """게시 전에 담당자가 확인할 판정 기준 초안. 분석 때 쓰는 초안과 같은 지시문으로 쓴다.

    채용 판단에 쓰면 안 되는 조건인 줄은 모델에게 묻지 않고 blocked로 돌려준다. 모델이 충족이나 미충족을 비운 줄은
    돌려주지 않아 담당자가 직접 쓰게 한다. 물을 줄이 없으면 모델을 부르지 않는다.
    """
    items: dict[int, RubricDraftItem] = {}
    targets: list[tuple[int, RubricDraftLine]] = []
    for index, line in enumerate(lines):
        if blocked_attribute(line.text, blind=posting.blind):
            items[index] = RubricDraftItem(
                category=line.category,
                text=line.text,
                criterion_type=CriterionType.SINGLE,
                met="",
                partial=None,
                unmet="",
                confirm="",
                blocked=True,
            )
        else:
            targets.append((index, line))
    if targets:
        draft = await _ask_draft(llm, [f"{line.category.value}: {line.text}" for _, line in targets], posting)
        by_number = {item.number: item for item in draft.items}
        for number, (index, line) in enumerate(targets, start=1):
            written = by_number.get(number)
            if written is None or not written.met.strip() or not written.unmet.strip():
                continue
            items[index] = RubricDraftItem(
                category=line.category,
                text=line.text,
                criterion_type=CriterionType(written.criterion_type),
                met=written.met.strip(),
                partial=None,
                unmet=written.unmet.strip(),
                confirm=written.confirm.strip(),
                blocked=False,
            )
    return RubricDrafts(items=[items[index] for index in sorted(items)])


def _with_confirm(note: Note, confirms: dict[str, str]) -> Note:
    for text, confirm in confirms.items():
        if note.text.startswith(f"'{text}'") and CONFIRM_MARK not in note.text:
            return note.model_copy(update={"text": f"{note.text}{CONFIRM_MARK}{confirm}"})
    return note


async def _ask_draft(llm: LlmClient, texts: list[str], posting: PostingContent) -> RubricDraft:
    listing = "\n".join(f"{number}. {text}" for number, text in enumerate(texts, start=1))
    user = (
        "공고 주요 업무:\n" + data_block("duties", "\n".join(posting.duties) or "(없음)") + "\n\n"
        "판정 기준을 쓸 문장:\n" + data_block("criteria", listing)
    )
    return await ask(llm, RubricDraft, system=DRAFT_SYSTEM, user=user)


def _apply(criterion: Criterion, draft: _Draft | None) -> Criterion:
    if draft is None or not draft.met.strip() or not draft.unmet.strip():
        return criterion
    rules = EvaluationRules(met=draft.met.strip(), unmet=draft.unmet.strip())
    return criterion.model_copy(
        update={"criterion_type": CriterionType(draft.criterion_type), "evaluation_rules": rules}
    )
