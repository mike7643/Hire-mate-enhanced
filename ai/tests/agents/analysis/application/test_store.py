from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date

import pytest
from application_context import COMPANY_ID, make_posting, make_rubric
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hiremate_ai.agents.analysis.application.graph import REVIEW_VERSION
from hiremate_ai.agents.analysis.application.store import DbReviewStore, Sessions, input_hash
from hiremate_ai.agents.analysis.application.types import ApplicationReview, Note, ScreeningRubric
from hiremate_ai.contract import ApplicantDetail, CriterionType, PostingContent
from hiremate_ai.db.application_review import ApplicationReviewRecord
from hiremate_ai.db.profile import ProfileStatus
from hiremate_ai.db.profile_store import load_profile


def sessions_of(session: AsyncSession) -> Sessions:
    """테스트 세션을 그대로 빌려준다. 닫지 않아야 테스트가 끝날 때 한꺼번에 되돌릴 수 있다."""

    @asynccontextmanager
    async def borrow() -> AsyncIterator[AsyncSession]:
        yield session

    return borrow


def review_of(applicant: ApplicantDetail, digest: str, **values: object) -> ApplicationReview:
    return ApplicationReview(
        version=REVIEW_VERSION, input_hash=digest, application_id=applicant.info.application_id, readable=True, **values
    )


def test_input_hash_changes_only_with_inputs_that_change_results(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    applicant, posting, rubric = sample_applicants["정유민"], make_posting(sample_posting), make_rubric()
    digest = input_hash(applicant, posting, rubric, REVIEW_VERSION, today=date(2026, 10, 27), recipe={"model": "fake"})

    def other(
        posting: PostingContent = posting,
        rubric: ScreeningRubric = rubric,
        version: str = REVIEW_VERSION,
    ) -> str:
        return input_hash(applicant, posting, rubric, version, today=date(2026, 10, 27), recipe={"model": "fake"})

    assert other(posting=posting.model_copy(update={"title": "새 제목"})) == digest
    assert other(posting=posting.model_copy(update={"qualifications": ["Git"]})) != digest
    # 공고의 경력 구분에 따라 비경력 근거의 판정이 달라진다
    assert other(posting=posting.model_copy(update={"career": "신입"})) != digest
    # 졸업 예정자를 받는다고 적었는지에 따라 학력 줄의 판정이 달라진다
    assert other(posting=posting.model_copy(update={"education": "학사 이상 (졸업 예정자 포함)"})) != digest
    # 평가 기준(버전 · 유형)이 바뀌면 저장된 결과를 다시 쓰지 않는다
    assert other(rubric=rubric.model_copy(update={"criteria_version": "test-2"})) != digest
    single = [criterion.model_copy(update={"criterion_type": CriterionType.SINGLE}) for criterion in rubric.criteria]
    assert other(rubric=rubric.model_copy(update={"criteria": single})) != digest
    assert other(version="다음 버전") != digest


async def test_saves_review_and_profile_then_finds_them(
    db_session: AsyncSession, sample_applicants: dict[str, ApplicantDetail]
) -> None:
    applicant = sample_applicants["정유민"]
    store = DbReviewStore(sessions_of(db_session))
    review = review_of(
        applicant,
        "a" * 64,
        career_years=4,
        last_company="한빛카드",
    )

    await store.save(review, applicant, make_rubric())
    again = review.model_copy(update={"holds": [Note(text="확인 필요", source="이력서")]})
    await store.save(again, applicant, make_rubric())

    assert (
        await store.find(
            applicant.info.application_id,
            "a" * 64,
            company_id=make_rubric().company_id,
            recruitment_id=make_rubric().recruitment_id,
        )
        == again
    )
    assert (
        await store.find(
            applicant.info.application_id,
            "b" * 64,
            company_id=make_rubric().company_id,
            recruitment_id=make_rubric().recruitment_id,
        )
        is None
    )
    assert (
        await store.latest(
            applicant.info.application_id,
            company_id=make_rubric().company_id,
            recruitment_id=make_rubric().recruitment_id,
        )
        == again
    )
    profile = await load_profile(
        db_session,
        company_id=COMPANY_ID,
        recruitment_id=make_rubric().recruitment_id,
        application_id=applicant.info.application_id,
    )
    assert profile is not None
    assert (profile.company_id, profile.status) == (COMPANY_ID, ProfileStatus.CHECK)


async def test_profile_rolls_back_with_review(
    db_session: AsyncSession, sample_applicants: dict[str, ApplicantDetail], monkeypatch: pytest.MonkeyPatch
) -> None:
    """분석 원본과 프로필은 한 커밋이다. 커밋이 실패하면 프로필도 남지 않는다."""
    applicant = sample_applicants["정유민"]
    store = DbReviewStore(sessions_of(db_session))

    async def fail() -> None:
        raise RuntimeError("커밋 실패")

    monkeypatch.setattr(db_session, "commit", fail)
    with pytest.raises(RuntimeError):
        await store.save(review_of(applicant, "a" * 64), applicant, make_rubric())
    monkeypatch.undo()
    await db_session.rollback()

    profile = await load_profile(
        db_session,
        company_id=COMPANY_ID,
        recruitment_id=make_rubric().recruitment_id,
        application_id=applicant.info.application_id,
    )
    assert profile is None


async def test_reviews_saved_in_an_older_shape_are_analyzed_again(
    db_session: AsyncSession, sample_applicants: dict[str, ApplicantDetail]
) -> None:
    applicant = sample_applicants["정유민"]
    store = DbReviewStore(sessions_of(db_session))
    await store.save(review_of(applicant, "a" * 64), applicant, make_rubric())
    record = await db_session.scalar(select(ApplicationReviewRecord))
    assert record is not None
    # 우대사항을 NCS 수행준거별로 매기던 때의 원본 모양 (항목에 판정 칸이 없다)
    record.review = {**record.review, "criteria": [{"number": 1, "content_no": "1-1", "level": "MET"}]}
    await db_session.flush()

    assert (
        await store.find(
            applicant.info.application_id,
            "a" * 64,
            company_id=make_rubric().company_id,
            recruitment_id=make_rubric().recruitment_id,
        )
        is None
    )
    assert (
        await store.latest(
            applicant.info.application_id,
            company_id=make_rubric().company_id,
            recruitment_id=make_rubric().recruitment_id,
        )
        is None
    )


def test_old_review_with_actor_loads() -> None:
    # 본인 여부를 빼기 전에 저장한 분석에는 actor, role이 남아 있다. 읽을 때 무시한다
    old = {
        "version": "old",
        "input_hash": "h",
        "application_id": "3f6b1c2e-8a4d-4f1e-9b7a-1d2c3e4f5a60",
        "readable": True,
        "facts": [{"kind": "PROJECT", "statement": "API 개발", "actor": "TEAM", "quotes": []}],
        "criteria": [
            {
                "criterion_id": "Q-01",
                "category": "QUALIFICATION",
                "text": "Java",
                "important": False,
                "criterion_type": "SINGLE",
                "verdict": "MET",
                "reason": "r",
                "role": "SELF",
            }
        ],
    }
    review = ApplicationReview.model_validate(old)
    assert review.facts[0].statement == "API 개발"
    assert "actor" not in type(review.facts[0]).model_fields
    assert "role" not in type(review.criteria[0]).model_fields
