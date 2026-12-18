"""지원자 프로필 표의 제약 테스트. Docker로 띄운 PostgreSQL에 실제로 넣어 본다."""

from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hiremate_ai.db.profile import ApplicationProfileRecord, ProfileClaimRecord


def profile_row(application_id: object) -> ApplicationProfileRecord:
    return ApplicationProfileRecord(
        application_id=application_id, company_id=uuid4(), recruitment_id=uuid4(), status="DONE", summary=""
    )


async def test_one_profile_per_application(db_session: AsyncSession) -> None:
    application_id = uuid4()
    db_session.add(profile_row(application_id))
    await db_session.flush()

    db_session.add(profile_row(application_id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_claims_go_with_their_profile(db_session: AsyncSession) -> None:
    profile = profile_row(uuid4())
    db_session.add(profile)
    await db_session.flush()
    db_session.add(
        ProfileClaimRecord(
            id=uuid4(),
            application_id=profile.application_id,
            seq=0,
            category="SKILL",
            agent="application",
            content="Kafka를 쓴다.",
            verification="UNCONFIRMED",
            source="이력서",
        )
    )
    await db_session.flush()

    await db_session.delete(profile)
    await db_session.flush()

    assert await db_session.scalar(select(func.count()).select_from(ProfileClaimRecord)) == 0
