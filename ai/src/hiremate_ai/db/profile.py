"""지원자 프로필 (FR-08, 13, 14).

분석 Agent(지원서, 평가, 면접)가 낸 결과를 지원자별로 쌓아 두고, Root Agent가 조건으로 지원자를 찾을 때 쓴다.
프로필은 ai 스키마의 두 표에 저장한다. 저장과 조회는 db.profile_store가 한다.

- ai.application_profiles: 지원서 하나에 한 줄. 경력 연수, 마지막 회사처럼 조건 검색에 쓰는 값
- ai.profile_claims: 프로필 항목 한 줄. 분류, 내용, 근거 문장과 그 출처, 확인 상태, 만든 Agent, 전형,
  한 일의 종류(action), 그 항목이 속한 회사나 프로젝트(experience), 항목에 나온 기술(skills)과 업무 분야(domains)

같은 지원서 안에서 공백과 대소문자만 다른 경험 이름은 처음 저장된 표기로 맞춰 같은 경험으로 둔다.
기술과 업무 분야는 항목마다 저장한 표기 그대로 둔다. 표기가 다른 같은 것(카프카와 Kafka)은 합치지 않는다.
기술 이름과 회사, 프로젝트 이름은 원문에 적힌 것만 들어오고(분석 Agent가 확인), 업무 분야는 모델이 근거 문장으로
분류한 값이다.

이 모듈의 CandidateProfile, ProfileItem은 표에서 읽은 값이다.

규칙
- 분석 Agent가 낸 값을 그대로 저장한다. 이 모듈은 점수를 다시 매기거나 문장을 고치지 않는다.
- 이름, 연락처는 backend에 있으므로 저장하지 않고 지원서 ID로만 연결한다.
- 나이, 성별, 출신 지역, 혼인 여부, 신체 조건은 저장하지 않는다 (아키텍처 규칙 6).
- 조회는 항상 기업, 채용 범위로 거른다 (아키텍처 규칙 4).
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from hiremate_ai.db.base import SCHEMA, Base


class ProfileStatus(StrEnum):
    """프로필 분석 상태."""

    DONE = "DONE"  # 분석을 마쳤다
    CHECK = "CHECK"  # 문서 본문이 비어 있는 등 근거가 부족해 담당자 확인이 필요하다
    FAILED = "FAILED"  # 분석이 실패했다. 마감 전에 다시 돌린다


class ItemCategory(StrEnum):
    """프로필 항목 분류. 새 분류가 필요하면 팀과 정한 뒤 여기에 더한다."""

    EXPERIENCE = "EXPERIENCE"  # 직무 경험 (예: 카드 결제 승인 시스템 개발 4년)
    DOMAIN = "DOMAIN"  # 업무 도메인 (예: 금융, 이커머스). "금융 경험자" 검색에 쓴다
    SKILL = "SKILL"  # 기술 · 역량 (예: Java, Spring, Kafka)
    QUALIFICATION = "QUALIFICATION"  # 공고 자격 조건 대조 결과 (예: 경력 3년 이상 충족)
    COMPANY_FIT = "COMPANY_FIT"  # 회사 인재상 · 문화와 관련된 경험
    STRENGTH = "STRENGTH"  # 평가 · 면접에서 드러난 강점
    CHECK = "CHECK"  # 근거가 부족해 확인이 필요한 점


class Verification(StrEnum):
    """프로필 항목의 확인 상태. 분류(무슨 내용인가)와 따로 '얼마나 확실한가'를 적는다 (아키텍처 3장, NFR-03).

    근거 문장이 없는 항목은 언제나 UNCONFIRMED다 ("근거가 없으면 '미확인'"). 값은 db.profile_store가 정한다.
    """

    CONFIRMED = "CONFIRMED"  # 평가 · 면접에서 확인됨
    EVIDENCED = "EVIDENCED"  # 원문(제출 문서 · 평가 자료 · 면접 답변)에 근거 문장이 있음
    UNCONFIRMED = "UNCONFIRMED"  # 근거가 없거나 아직 확인되지 않음 ('미확인')
    CONFLICT = "CONFLICT"  # 자료끼리 어긋남 ('상충'. 예: 서류와 면접 답변이 다름)


class ItemAgent(StrEnum):
    """항목을 만든 분석 Agent. 같은 Agent가 다시 분석하면 그 Agent의 항목만 바꾼다."""

    APPLICATION = "application"  # 지원서 분석
    ASSESSMENT = "assessment"  # 평가 분석
    INTERVIEW = "interview"  # 면접 분석


@dataclass(frozen=True)
class ProfileItem:
    """프로필 항목 한 줄 (Claim). 내용과 근거 문장, 출처, 확인 상태를 함께 둔다 (아키텍처 규칙 7)."""

    id: UUID
    category: str  # ItemCategory 값
    agent: str  # ItemAgent 값
    content: str  # 정리한 내용 (예: "금융 (카드 결제 · 정산)")
    evidence: str | None  # 원문에서 찾은 근거 문장. 없으면 None
    verification: str  # Verification 값 (확인 상태)
    source: str  # 출처 (예: 이력서, 자기소개서, 평가 결과, 면접 답변)
    stage_id: UUID | None  # 평가 · 면접 항목이면 그 전형 ID. 지원서 항목은 None
    created_at: datetime
    experience: str | None = None  # 이 항목이 속한 회사 · 프로젝트 이름. 없으면 None
    action: str | None = None  # 한 일의 종류 (DEVELOP, OPERATE 등). 없으면 None
    skills: tuple[str, ...] = ()  # 항목에 나온 기술 · 도구 이름. 이름 순서
    domains: tuple[str, ...] = ()  # 항목의 업무 분야. 이름 순서


@dataclass(frozen=True)
class CandidateProfile:
    """지원자 한 명의 프로필 (ApplicationProfile). 지원서(application_id)마다 하나다."""

    # backend의 지원서 · 기업 · 채용 ID
    application_id: UUID
    company_id: UUID
    recruitment_id: UUID
    status: str  # ProfileStatus 값
    # 조건 검색에 쓰는 값. 분석 전이거나 찾지 못하면 None
    career_years: int | None
    last_company: str | None
    summary: str
    created_at: datetime
    updated_at: datetime
    # 저장된 순서
    items: list[ProfileItem] = field(default_factory=list)


class ApplicationProfileRecord(Base):
    """ai.application_profiles 한 줄. 지원서(application_id)마다 하나다."""

    __tablename__ = "application_profiles"
    __table_args__ = (Index("ix_application_profiles_scope", "company_id", "recruitment_id"),)

    # backend의 지원서, 기업, 채용 ID. 다른 스키마라 외래 키는 걸지 않는다
    application_id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    recruitment_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(10))  # ProfileStatus 값
    career_years: Mapped[int | None]
    last_company: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProfileClaimRecord(Base):
    """ai.profile_claims 한 줄. 프로필 항목 하나다. 프로필을 지우면 함께 지워진다."""

    __tablename__ = "profile_claims"
    __table_args__ = (Index("ix_profile_claims_application_id", "application_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.application_profiles.application_id", ondelete="CASCADE")
    )
    seq: Mapped[int]  # 한 번에 저장한 항목 안의 순서
    category: Mapped[str] = mapped_column(String(20))  # ItemCategory 값
    agent: Mapped[str] = mapped_column(String(20))  # ItemAgent 값
    stage_id: Mapped[UUID | None]  # 평가, 면접 항목이면 그 전형 ID
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)  # 원문 근거 문장. 없으면 None
    verification: Mapped[str] = mapped_column(String(12))  # Verification 값
    source: Mapped[str] = mapped_column(String(50))  # 근거 문장이 나온 자료 (이력서, 면접 답변 등)
    experience: Mapped[str | None] = mapped_column(String(200))  # 이 항목이 속한 회사, 프로젝트 이름
    action: Mapped[str | None] = mapped_column(String(20))  # 한 일의 종류 (DEVELOP, OPERATE 등)
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    domains: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
