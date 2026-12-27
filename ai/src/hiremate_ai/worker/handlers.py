"""작업 유형별 처리 함수. 유형은 ai 서버 경로와 같은 '{agent}/{method}'이고, 처리 함수는 Agent가 공개한 함수를 부른다.

처리 함수는 payload(요청 본문)를 받아 결과(응답 본문)를 돌려준다. 다시 해도 같은 결과일 실패는 PermanentError로 알린다.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiremate_ai.agents.analysis.application import analyze_application, index_document, normalize_document
from hiremate_ai.agents.analysis.application.normalize import (
    NormalizationCoverageError,
    NormalizationIntegrityError,
    NormalizationLimitError,
)
from hiremate_ai.agents.analysis.application.present import to_analysis
from hiremate_ai.agents.analysis.application.service import RubricScopeError
from hiremate_ai.agents.analysis.application.store import ReviewStore
from hiremate_ai.agents.analysis.application.types import AnalyzeRequest
from hiremate_ai.agents.generation.interview import generate_questions, load_review
from hiremate_ai.agents.generation.interview.router import QuestionsRequest
from hiremate_ai.agents.generation.interview.types import InterviewQuestionDraft
from hiremate_ai.agents.generation.report import compose_report, enrich
from hiremate_ai.agents.generation.report.enrich import DbStageItems
from hiremate_ai.agents.intake import read_application_files
from hiremate_ai.agents.intake.extract import MarkdownReader
from hiremate_ai.agents.intake.pages import PageReader
from hiremate_ai.agents.intake.transcribe import transcribe_documents
from hiremate_ai.agents.intake.types import DocumentTranscribeRequest, IntakeReading, IntakeReadRequest
from hiremate_ai.api import assessment, interview, report
from hiremate_ai.config import settings
from hiremate_ai.contract import DocumentIndexRequest, DocumentNormalizationRequest, NormalizedDocument
from hiremate_ai.db.profile_store import ProfileScopeError
from hiremate_ai.llm.batch_state import current_batch_job
from hiremate_ai.llm.call_log import without_bodies
from hiremate_ai.llm.client import LlmClient, StructuredLlmClient
from hiremate_ai.llm.tracing import traced
from hiremate_ai.tools.embedding import Embedder, get_embedder

Handler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
# 끝나기 전에 알리는 중간 결과 (작업 유형, 대상, 결과 JSON). backend가 상태를 물을 때 읽는다
Progress = Callable[[str, str, dict[str, Any]], Awaitable[None]]


class PermanentError(Exception):
    """다시 시도해도 같은 결과인 실패. 워커가 재시도하지 않고 바로 FAILED 결과를 보낸다."""


def job_handlers(
    llm: LlmClient,
    store: ReviewStore,
    sessions: async_sessionmaker[AsyncSession],
    *,
    application_llm: LlmClient | None = None,
    normalization_llm_factory: Callable[[], StructuredLlmClient] | None = None,
    document_embedder: Embedder | None = None,
    page_reader: PageReader | None = None,
) -> Mapping[str, Handler]:
    """워커가 처리하는 작업 유형. 자료가 들어오거나 전형이 시작될 때 미리 돌리는 분석 · 생성과 리포트를 둔다.

    Chat과 화면에서 기다리는 요청은 워커를 거치지 않고 ai 서버 경로로 바로 받는다.
    """

    # 지원서 하나의 분석 시간 한도는 기술 오류로 다시 시도한 시간까지 합친다 (시도마다 새로 주지 않는다)
    started: dict[str, float] = {}

    async def application_analyze(payload: dict[str, Any]) -> dict[str, Any]:
        request = AnalyzeRequest.model_validate(payload)
        key = str(request.applicant.info.application_id)
        now = asyncio.get_running_loop().time()
        batch = current_batch_job()
        remaining = (
            batch.deadline - time.time()
            if batch is not None
            else settings.application_timeout_seconds - (now - started.setdefault(key, now))
        )
        try:
            if remaining <= 0:
                raise PermanentError("지원서 분석 시간 한도를 다 썼다")
            review = await analyze_application(
                application_llm if application_llm is not None else llm,
                store,
                request.applicant,
                request.posting,
                request.rubric,
                budget_seconds=remaining,
                today=batch.today if batch is not None else None,
            )
        except RubricScopeError as error:
            started.pop(key, None)
            raise PermanentError(str(error)) from error
        except PermanentError:
            started.pop(key, None)
            raise
        started.pop(key, None)
        return to_analysis(review).model_dump(mode="json")

    async def assessment_analyze(payload: dict[str, Any]) -> dict[str, Any]:
        request = assessment.AnalyzeRequest.model_validate(payload)
        async with sessions() as session:
            try:
                result = await assessment.analyze_and_save(request.input, llm, session)
            except ProfileScopeError as error:
                raise PermanentError(str(error)) from error
        return result.model_dump(mode="json")

    async def interview_analyze(payload: dict[str, Any]) -> dict[str, Any]:
        request = interview.AnalyzeRequest.model_validate(payload)
        async with sessions() as session:
            try:
                result = await interview.analyze_and_save(request.input, llm, session)
            except ProfileScopeError as error:
                raise PermanentError(str(error)) from error
        return result.model_dump(mode="json")

    async def report_compose(payload: dict[str, Any]) -> dict[str, Any]:
        # 전형 결과 · 지원자 비교 · 최종 리포트. backend가 만든 묶음만 읽고 DB를 조회하지 않는다
        request = report.ComposeRequest.model_validate(payload)
        bundle = await enrich(request.bundle, store, DbStageItems(sessions))
        return (await compose_report(bundle, llm)).model_dump(mode="json")

    async def interview_questions(payload: dict[str, Any]) -> dict[str, Any]:
        # 면접 전형이 시작될 때 지원자마다 미리 만드는 맞춤 질문 (FR-27). Chat 요청은 ai 서버 경로로 바로 받는다
        request = QuestionsRequest.model_validate(payload)
        # 서류 전형 Agent가 저장한 상세 판정이 있으면 그것으로 빈틈을 고른다 (없으면 요청의 요약으로)
        review = await load_review(
            store, request.applicant, company_id=request.company.company_id if request.company else None
        )
        drafts: list[InterviewQuestionDraft] = []
        await generate_questions(
            llm,
            applicant=request.applicant,
            posting=request.posting,
            analysis=request.analysis,
            interview=request.interview,
            focus=request.focus,
            question_count=request.question_count,
            company=request.company,
            review=review,
            drafts=drafts,
        )
        return {"questions": [draft.model_dump(mode="json") for draft in drafts]}

    async def application_normalize(payload: dict[str, Any]) -> dict[str, Any]:
        request = DocumentNormalizationRequest.model_validate(payload)
        normalizer = normalization_llm_factory() if normalization_llm_factory is not None else llm
        try:
            result = await normalize_document(normalizer, request)
        except (NormalizationCoverageError, NormalizationIntegrityError, NormalizationLimitError) as error:
            # 같은 입력이면 같은 결과다. 모델을 다시 부르지 않고 실패로 두어 PDF 추출 글을 쓰게 한다.
            raise PermanentError(str(error)) from error
        return result.model_dump(mode="json", by_alias=True)

    async def application_transcribe(payload: dict[str, Any]) -> dict[str, Any]:
        # 글자가 없는 PDF를 담당자가 다시 읽게 했다. 쪽 이미지를 읽을 모델이 없으면 다시 해도 읽지 못한다
        try:
            request = DocumentTranscribeRequest.model_validate(payload)
        except ValidationError as error:
            # 오류 글에는 PDF 원본이 실릴 수 있어 옮기지 않는다
            raise PermanentError("서류를 다시 읽는 요청 형식이 맞지 않는다") from error
        if page_reader is None:
            raise PermanentError("쪽 이미지를 읽는 모델이 꺼져 있다 (INTAKE_EXTRACTOR)")
        with without_bodies():
            transcript = await transcribe_documents(request, page_reader)
        return transcript.model_dump(mode="json", by_alias=True)

    async def application_index_document(payload: dict[str, Any]) -> dict[str, Any]:
        request = DocumentIndexRequest.model_validate(payload)
        async with sessions() as session, session.begin():
            result = await index_document(
                session, document_embedder or get_embedder(), request, model=settings.ncs_model
            )
        return result.model_dump(mode="json", by_alias=True)

    handlers: dict[str, Handler] = {
        "application/analyze": application_analyze,
        "application/normalize": application_normalize,
        "application/index-document": application_index_document,
        "application/transcribe": application_transcribe,
        "interview/questions": interview_questions,
        "assessment/analyze": assessment_analyze,
        "interview-analyst/analyze": interview_analyze,
        "report/compose": report_compose,
    }
    return {job_type: _traced(job_type, handler) for job_type, handler in handlers.items()}


def intake_handlers(
    llm: StructuredLlmClient,
    *,
    normalization_llm_factory: Callable[[], StructuredLlmClient] | None = None,
    progress: Progress | None = None,
    markdown: MarkdownReader | None = None,
    page_reader: PageReader | None = None,
) -> Mapping[str, Handler]:
    """지원자가 제출 전에 올린 파일 읽기 (intake/read). HR 작업과 다른 스트림의 워커가 처리한다.

    제출 전 자료라 모델 호출 로그에 프롬프트와 답 본문을 남기지 않는다. 파일이 여럿이면 한 파일을 다 읽을 때마다
    그때까지 채운 칸을 progress로 알려 지원자 화면이 먼저 보이게 한다.
    """

    async def intake_read(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            request = IntakeReadRequest.model_validate(payload)
        except ValidationError as error:
            raise PermanentError("파일 읽기 요청 형식이 맞지 않는다") from error
        normalizer = normalization_llm_factory() if normalization_llm_factory is not None else llm

        async def normalize(document: DocumentNormalizationRequest) -> NormalizedDocument:
            return await normalize_document(normalizer, document)

        async def file_read(partial: IntakeReading) -> None:
            if progress is not None:
                await progress("intake/read", str(request.reading_id), partial.model_dump(mode="json", by_alias=True))

        with without_bodies():
            reading = await read_application_files(llm, request, normalize, file_read, markdown, page_reader)
        return reading.model_dump(mode="json", by_alias=True)

    return {"intake/read": _traced("intake/read", intake_read)}


def _traced(job_type: str, handler: Handler) -> Handler:
    """작업 하나의 시도 한 번을 Langfuse 기록 하나로 묶는다 (추적을 켰을 때만)."""

    async def run(payload: dict[str, Any]) -> dict[str, Any]:
        with traced(job_type):
            return await handler(payload)

    return run
