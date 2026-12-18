"""지원자 프로필 저장과 조회 (FR-08). 프로필 표(db.profile)를 읽고 쓰는 SQL은 이 모듈에만 둔다.

분석 Agent(지원서, 평가, 면접)가 분석을 마치면 save_profile을 불러 결과를 프로필에 넣는다.

규칙
- 받은 값을 그대로 저장한다. 점수를 다시 매기거나 문장을 고치지 않는다 (다른 역할의 결과를 재해석하지 않음).
- 같은 Agent가 같은 전형을 다시 분석하면 그 Agent, 전형의 항목만 새 결과로 바꾸고 다른 항목은 그대로 둔다.
- 제출 문서를 함께 주면 근거 문장이 원문에 있는지 확인하고, 없으면 그 항목을 버린다 (아키텍처 규칙 7).
- 항목마다 확인 상태를 적는다. 넘기지 않으면 근거 문장이 있으면 근거 있음, 없으면 미확인이다.
  근거 문장이 없는 항목은 무엇을 넘겼든 미확인이다 ("근거가 없으면 '미확인'").
- 저장은 받은 세션에 쓰고 커밋하지 않는다. 부른 쪽이 분석 원본과 함께 커밋하므로 둘이 어긋나지 않는다.
  같은 지원서의 저장은 프로필 줄을 잠가 차례로 실행한다.
- 조회는 기업, 채용이 맞는 프로필만 돌려준다 (아키텍처 규칙 4).

사용 예 (지원서 분석 Agent)
    profile = await save_profile(
        session,
        company_id=company_id,
        recruitment_id=applicant.info.recruitment_id,
        application_id=applicant.info.application_id,
        agent=ItemAgent.APPLICATION,
        fields=ProfileFields(status=ProfileStatus.DONE, career_years=4, ...),
        items=[NewItem(category=ItemCategory.DOMAIN, content="금융 (카드 결제)", evidence="...", source="이력서")],
        documents=applicant.documents,
    )
    await session.commit()
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from hiremate_ai.agents.guardrails import evidence_source
from hiremate_ai.contract import ApplicantDocument
from hiremate_ai.db.profile import (
    ApplicationProfileRecord,
    CandidateProfile,
    ItemAgent,
    ItemCategory,
    ProfileClaimRecord,
    ProfileItem,
    ProfileStatus,
    Verification,
)

logger = logging.getLogger(__name__)


class _Input(BaseModel):
    """필드는 snake_case, JSON 이름은 camelCase다 (contract.py와 같은 규칙)."""

    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, validate_by_alias=True, serialize_by_alias=True, frozen=True
    )


class ProfileFields(_Input):
    """지원서 분석이 정하는 지원자 요약 값. 평가, 면접 분석은 넘기지 않는다."""

    status: ProfileStatus
    career_years: int | None
    last_company: str | None
    summary: str = ""


class NewItem(_Input):
    """프로필에 넣을 항목 한 줄."""

    category: ItemCategory
    content: str
    evidence: str | None = None  # 원문 근거 문장. 근거가 없는 항목(확인 필요 등)은 None
    source: str  # 출처 (이력서, 자기소개서, 평가 결과, 면접 답변 등)
    # 확인 상태. 평가, 면접 분석이 확인됨, 상충을 알 때 넘긴다. 비우면 근거 문장으로 정한다
    verification: Verification | None = None
    # 항목끼리 잇는 값. 분석 Agent가 원문에서 확인한 것만 넘긴다. 이 모듈은 이름을 고치거나 채우지 않는다
    experience: str | None = None  # 이 항목이 속한 회사, 프로젝트 이름
    action: str | None = None  # 한 일의 종류 (DEVELOP, OPERATE 등)
    skills: tuple[str, ...] = ()  # 항목에 나온 기술, 도구 이름
    domains: tuple[str, ...] = ()  # 항목의 업무 분야


class ProfileScopeError(ValueError):
    """이미 있는 프로필과 기업, 채용이 다를 때. 다른 기업의 프로필을 덮어쓰지 않게 막는다 (아키텍처 규칙 4)."""


async def save_profile(
    session: AsyncSession,
    *,
    company_id: UUID,
    recruitment_id: UUID,
    application_id: UUID,
    agent: ItemAgent,
    items: Sequence[NewItem],
    fields: ProfileFields | None = None,
    stage_id: UUID | None = None,
    documents: Sequence[ApplicantDocument] = (),
) -> CandidateProfile:
    """분석 결과를 지원자 프로필에 저장하고 저장된 프로필을 돌려준다. 커밋은 부른 쪽이 한다.

    agent: 결과를 낸 분석 Agent. 이 Agent가 stage_id 전형에서 쓴 이전 항목만 바뀐다.
    fields: 지원서 분석이면 넘긴다. 없으면 요약 값은 그대로 둔다.
    stage_id: 평가, 면접 분석이면 그 전형 ID. 지원서 분석은 None.
    documents: 근거 문장을 확인할 제출 문서. 비우면 확인하지 않는다 (평가 결과, 면접 답변처럼 문서가 아닌 자료).
    """
    checked = [item for item in (_checked(item, documents) for item in items) if item is not None]
    if len(checked) < len(items):
        logger.info("근거 문장을 원문에서 찾지 못한 항목 %d개를 버렸다 (%s)", len(items) - len(checked), application_id)

    now = datetime.now(UTC)
    # 1) 지원서 분석 전에 다른 결과가 먼저 오면 요약 값 없이 '확인 필요'로 만들어 둔다.
    #    프로필 줄을 잠가 같은 지원서의 저장이 차례로 실행되게 한다
    await session.execute(
        insert(ApplicationProfileRecord)
        .values(
            application_id=application_id,
            company_id=company_id,
            recruitment_id=recruitment_id,
            status=ProfileStatus.CHECK.value,
            summary="",
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["application_id"])
    )
    profile = await session.scalar(
        select(ApplicationProfileRecord)
        .where(ApplicationProfileRecord.application_id == application_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert profile is not None
    if (profile.company_id, profile.recruitment_id) != (company_id, recruitment_id):
        raise ProfileScopeError(f"지원서 {application_id}의 프로필은 다른 기업, 채용에 속한다")

    if fields is not None:
        profile.status = fields.status.value
        profile.career_years = fields.career_years
        profile.last_company = fields.last_company
        profile.summary = fields.summary
    profile.updated_at = now

    # 2) 같은 Agent, 같은 전형의 이전 항목은 지우고 새 항목을 더한다
    same_stage = ProfileClaimRecord.stage_id.is_(None) if stage_id is None else ProfileClaimRecord.stage_id == stage_id
    await session.execute(
        delete(ProfileClaimRecord).where(
            ProfileClaimRecord.application_id == application_id,
            ProfileClaimRecord.agent == agent.value,
            same_stage,
        )
    )
    titles = await _experience_titles(session, application_id)
    session.add_all(
        ProfileClaimRecord(
            id=uuid4(),
            application_id=application_id,
            seq=seq,
            category=item.category.value,
            agent=agent.value,
            stage_id=stage_id,
            content=item.content,
            evidence=item.evidence,
            verification=_verification(item).value,
            source=item.source,
            experience=_experience(titles, item.experience),
            action=item.action,
            skills=_names(item.skills),
            domains=_names(item.domains),
            created_at=now,
        )
        for seq, item in enumerate(checked)
    )
    await session.flush()
    saved = await load_profiles(
        session, company_id=company_id, recruitment_id=recruitment_id, application_ids=[application_id]
    )
    return saved[0]


async def load_profiles(
    session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_ids: Sequence[UUID]
) -> list[CandidateProfile]:
    """기업, 채용이 맞는 프로필을 항목과 함께 읽는다. 받은 지원서 순서로 돌려주고 프로필이 없는 지원서는 뺀다."""
    order = list(dict.fromkeys(application_ids))
    if not order:
        return []
    profiles = (
        await session.scalars(
            select(ApplicationProfileRecord)
            .where(
                ApplicationProfileRecord.application_id.in_(order),
                ApplicationProfileRecord.company_id == company_id,
                ApplicationProfileRecord.recruitment_id == recruitment_id,
            )
            .execution_options(populate_existing=True)
        )
    ).all()
    claims: dict[UUID, list[ProfileItem]] = {profile.application_id: [] for profile in profiles}
    if claims:
        rows = await session.scalars(
            select(ProfileClaimRecord)
            .where(ProfileClaimRecord.application_id.in_(list(claims)))
            .order_by(ProfileClaimRecord.created_at, ProfileClaimRecord.seq)
            .execution_options(populate_existing=True)
        )
        for row in rows:
            claims[row.application_id].append(_item(row))
    found = {profile.application_id: _profile(profile, claims[profile.application_id]) for profile in profiles}
    return [found[application_id] for application_id in order if application_id in found]


async def load_profile(
    session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_id: UUID
) -> CandidateProfile | None:
    """프로필 하나. 없거나 기업, 채용이 다르면 None."""
    found = await load_profiles(
        session, company_id=company_id, recruitment_id=recruitment_id, application_ids=[application_id]
    )
    return found[0] if found else None


async def load_company_names(
    session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_ids: Sequence[UUID]
) -> set[str]:
    """기업, 채용이 맞는 지원자들의 경력에 나온 회사 이름. 회사와 나누지 않는 프로젝트 이름도 들어 있다."""
    if not application_ids:
        return set()
    in_scope = select(ApplicationProfileRecord.application_id).where(
        ApplicationProfileRecord.application_id.in_(list(application_ids)),
        ApplicationProfileRecord.company_id == company_id,
        ApplicationProfileRecord.recruitment_id == recruitment_id,
    )
    last = await session.scalars(
        select(ApplicationProfileRecord.last_company).where(ApplicationProfileRecord.application_id.in_(in_scope))
    )
    titles = await session.scalars(
        select(ProfileClaimRecord.experience).where(ProfileClaimRecord.application_id.in_(in_scope)).distinct()
    )
    return {name for name in [*last, *titles] if name}


async def profile_owner(session: AsyncSession, application_id: UUID) -> tuple[UUID, UUID] | None:
    """프로필이 속한 (기업, 채용). 프로필이 없으면 None."""
    row = (
        await session.execute(
            select(ApplicationProfileRecord.company_id, ApplicationProfileRecord.recruitment_id).where(
                ApplicationProfileRecord.application_id == application_id
            )
        )
    ).first()
    return None if row is None else (row[0], row[1])


async def _experience_titles(session: AsyncSession, application_id: UUID) -> dict[str, str]:
    """그 지원서에 이미 저장된 경험 이름. 같은 이름으로 보는 값마다 처음 저장된 표기다."""
    rows = await session.scalars(
        select(ProfileClaimRecord.experience)
        .where(ProfileClaimRecord.application_id == application_id, ProfileClaimRecord.experience.is_not(None))
        .order_by(ProfileClaimRecord.created_at, ProfileClaimRecord.seq)
    )
    titles: dict[str, str] = {}
    for title in rows:
        if title:
            titles.setdefault(_name_key(title), title)
    return titles


def _experience(titles: dict[str, str], name: str | None) -> str | None:
    """경험 이름을 같은 지원서에서 처음 저장된 표기로 맞춘다. 처음 보는 이름이면 그 표기를 기억한다."""
    if not name or not _name_key(name):
        return None
    return titles.setdefault(_name_key(name), name)


def _name_key(name: str) -> str:
    """같은 이름인지 가르는 값. 대소문자와 공백만 무시한다. 표기가 다른 같은 이름은 합치지 않는다."""
    return "".join(name.casefold().split())


def _names(names: Sequence[str]) -> list[str]:
    """기술, 업무 분야 이름. 앞뒤 공백을 떼고, 대소문자와 공백만 다른 이름은 처음 것 하나만 둔다."""
    found: dict[str, str] = {}
    for name in names:
        key = _name_key(name)
        if key:
            found.setdefault(key, name.strip())
    return list(found.values())


def _item(row: ProfileClaimRecord) -> ProfileItem:
    return ProfileItem(
        id=row.id,
        category=row.category,
        agent=row.agent,
        content=row.content,
        evidence=row.evidence,
        verification=row.verification,
        source=row.source,
        stage_id=row.stage_id,
        created_at=row.created_at,
        experience=row.experience,
        action=row.action,
        skills=tuple(sorted(row.skills)),
        domains=tuple(sorted(row.domains)),
    )


def _profile(row: ApplicationProfileRecord, items: list[ProfileItem]) -> CandidateProfile:
    return CandidateProfile(
        application_id=row.application_id,
        company_id=row.company_id,
        recruitment_id=row.recruitment_id,
        status=row.status,
        career_years=row.career_years,
        last_company=row.last_company,
        summary=row.summary,
        created_at=row.created_at,
        updated_at=row.updated_at,
        items=items,
    )


def _checked(item: NewItem, documents: Sequence[ApplicantDocument]) -> NewItem | None:
    """근거 문장이 원문에 있으면 실제 문서 이름으로 출처를 맞춰 돌려주고, 없으면 None."""
    if item.evidence is None or not documents:
        return item
    found = evidence_source(item.evidence, documents)
    if found is None:
        return None
    return item.model_copy(update={"source": found.label})


def _verification(item: NewItem) -> Verification:
    """항목의 확인 상태를 정한다."""
    # 1) 근거 문장이 없으면 무엇을 넘겼든 미확인 (근거 없이 '확인됨'을 적지 못하게)
    if item.evidence is None:
        return Verification.UNCONFIRMED
    # 2) 분석 Agent가 넘긴 값이 있으면 그대로, 없으면 근거 있음
    return item.verification or Verification.EVIDENCED
