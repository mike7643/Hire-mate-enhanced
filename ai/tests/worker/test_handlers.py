import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from application_context import YUMIN_SUMMARY, make_posting, make_rubric, scripted, yumin_script
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiremate_ai.agents.analysis.application.types import ApplicationReview, ScreeningRubric
from hiremate_ai.agents.analysis.assessment import AssessmentInput
from hiremate_ai.agents.analysis.interview import InterviewAnalysisInput
from hiremate_ai.agents.generation.report import ComposedReport, ReportBundle
from hiremate_ai.agents.intake.pages import PageBlock, PageRead
from hiremate_ai.agents.intake.reading import CareerFill, Fill, LineFill
from hiremate_ai.api import interview
from hiremate_ai.api.assessment import AnalyzeResult
from hiremate_ai.contract import ApplicantDetail, PostingContent
from hiremate_ai.db.analysis_store import AnalysisArtifactStore
from hiremate_ai.db.profile import ProfileStatus
from hiremate_ai.db.profile_store import ProfileScopeError
from hiremate_ai.llm import tracing
from hiremate_ai.llm.call_log import CallRecord, bodiless
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.fake import FakeLlm, LlmCall
from hiremate_ai.worker import handlers as worker_handlers
from hiremate_ai.worker.handlers import PermanentError, intake_handlers, job_handlers

CONTRACT_DIR = Path(__file__).resolve().parents[3] / "contract"
# DB에 붙지 않는 세션. Assessment 처리 함수는 저장 함수를 바꿔 끼워 세션을 쓰지 않는다
SESSIONS: async_sessionmaker[AsyncSession] = async_sessionmaker()
REPORT_BUNDLE_JSON = (CONTRACT_DIR / "ReportBundle.json").read_text(encoding="utf-8")
COMPOSED_REPORT_JSON = (CONTRACT_DIR / "ComposedReport.json").read_text(encoding="utf-8")


class MemoryStore:
    def __init__(self) -> None:
        self.artifacts: AnalysisArtifactStore | None = None
        self.reviews: dict[tuple[UUID, str], ApplicationReview] = {}

    async def find(
        self, application_id: UUID, input_hash: str, *, company_id: UUID, recruitment_id: UUID
    ) -> ApplicationReview | None:
        return self.reviews.get((application_id, input_hash))

    async def latest(self, application_id: UUID, *, company_id: UUID, recruitment_id: UUID) -> ApplicationReview | None:
        return None

    async def save(self, review: ApplicationReview, applicant: ApplicantDetail, rubric: ScreeningRubric) -> None:
        self.reviews[(review.application_id, review.input_hash)] = review


def payload(applicant: ApplicantDetail, posting: PostingContent, rubric: ScreeningRubric) -> dict[str, object]:
    """backend가 작업에 넣는 요청 본문 (contract/Job.json의 payload)."""
    return {
        "applicant": applicant.model_dump(mode="json"),
        "posting": make_posting(posting).model_dump(mode="json"),
        "rubric": rubric.model_dump(mode="json"),
    }


async def test_application_analyze_returns_backend_summary(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    handle = job_handlers(scripted(yumin_script()), MemoryStore(), SESSIONS)["application/analyze"]

    result = await handle(payload(sample_applicants["정유민"], sample_posting, make_rubric()))

    assert result == YUMIN_SUMMARY


async def test_only_application_uses_the_dedicated_batch_model(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    instant = FakeLlm()
    batch = scripted(yumin_script())
    handle = job_handlers(instant, MemoryStore(), SESSIONS, application_llm=batch)["application/analyze"]

    result = await handle(payload(sample_applicants["정유민"], sample_posting, make_rubric()))

    assert result == YUMIN_SUMMARY
    assert not instant.calls


async def test_each_job_is_one_trace(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent, langfuse: InMemorySpanExporter
) -> None:
    handle = job_handlers(scripted(yumin_script()), MemoryStore(), SESSIONS)["application/analyze"]

    await handle(payload(sample_applicants["정유민"], sample_posting, make_rubric()))

    tracing._client().flush()
    created = langfuse.get_finished_spans()
    roots = [span for span in created if span.parent is None]
    assert len(roots) == 1
    root = roots[0]
    assert root.name == "application/analyze"
    assert root.context is not None
    assert len(created) > 1
    assert all(span.context is not None and span.context.trace_id == root.context.trace_id for span in created)


async def test_rubric_of_another_recruitment_is_permanent(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    rubric = make_rubric().model_copy(update={"recruitment_id": uuid4()})
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["application/analyze"]

    with pytest.raises(PermanentError):
        await handle(payload(sample_applicants["정유민"], sample_posting, rubric))


ASSESSMENT_JSON: dict[str, Any] = {
    "companyId": str(uuid4()),
    "recruitmentId": str(uuid4()),
    "stageId": str(uuid4()),
    "applicationId": str(uuid4()),
    "stageName": "직무역량 평가",
    "total": 82.5,
    "areas": {"의사소통능력": 80, "수리능력": None},
    "grade": "B",
    "submission": None,
    "url": None,
    "note": "코드 구조 설명이 명확했음",
}


async def test_assessment_analyze_saves_through_the_route_function(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[AssessmentInput] = []

    async def analyze_and_save(data: AssessmentInput, llm: LlmClient, session: AsyncSession) -> AnalyzeResult:
        received.append(data)
        return AnalyzeResult(status=ProfileStatus.DONE, saved=2, dropped=1)

    monkeypatch.setattr(worker_handlers.assessment, "analyze_and_save", analyze_and_save)
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["assessment/analyze"]

    result = await handle({"input": ASSESSMENT_JSON})

    assert result == {"status": "DONE", "saved": 2, "dropped": 1}
    assert str(received[0].application_id) == ASSESSMENT_JSON["applicationId"]
    assert received[0].areas["수리능력"] is None


async def test_assessment_of_another_company_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    async def analyze_and_save(data: AssessmentInput, llm: LlmClient, session: AsyncSession) -> AnalyzeResult:
        raise ProfileScopeError("다른 채용의 프로필이다")

    monkeypatch.setattr(worker_handlers.assessment, "analyze_and_save", analyze_and_save)
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["assessment/analyze"]

    with pytest.raises(PermanentError):
        await handle({"input": ASSESSMENT_JSON})


async def test_report_compose_reads_only_the_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    """backend가 넣는 리포트 작업: 요청 본문은 POST /agents/report/compose와 같고, 결과는 ComposedReport다."""
    composed = ComposedReport.model_validate_json(COMPOSED_REPORT_JSON)
    received: list[ReportBundle] = []

    async def compose_report(data: ReportBundle, llm: LlmClient) -> ComposedReport:
        received.append(data)
        return composed

    monkeypatch.setattr(worker_handlers, "compose_report", compose_report)
    result = await job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["report/compose"](
        {"bundle": json.loads(REPORT_BUNDLE_JSON)}
    )

    assert received[0].targets == ["A-0017", "A-0026"]
    assert result["spec"]["sections"][0]["blocks"][0]["type"] == "rings"
    assert result["fallback"] is False


async def test_interview_questions_returns_questions_made_by_the_agent(
    monkeypatch: pytest.MonkeyPatch, sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    """면접 전형이 시작될 때 backend가 넣는 작업: 요청 본문은 POST /agents/interview/questions와 같다."""
    received: list[dict[str, Any]] = []

    async def generate_questions(llm: LlmClient, **kwargs: Any) -> list[str]:
        received.append(kwargs)
        from hiremate_ai.agents.generation.interview.types import InterviewQuestionDraft

        texts = ["1분 자기소개 부탁드립니다.", "결제 승인 API에서 맡은 역할을 말해 주세요."]
        kwargs["drafts"].extend(InterviewQuestionDraft(text=text, reason="생성 시 선택한 근거") for text in texts)
        return texts

    monkeypatch.setattr(worker_handlers, "generate_questions", generate_questions)
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["interview/questions"]
    analysis: dict[str, Any] = {
        "conditions": [],
        "notable": [],
        "checks": [],
        "holds": [],
        "criteriaVersion": None,
        "scoreStatus": "HELD",
        "documentScore": None,
        "qualificationStatus": "UNDETERMINED",
        "qualificationRate": None,
        "qualificationScore": None,
        "qualificationMax": 0,
        "preferenceScore": None,
        "preferenceMax": 0,
        "criteria": [],
        "summaries": [],
        "highlights": [],
    }
    interview: dict[str, Any] = {"applicationId": str(uuid4()), "schedule": None, "questions": [], "previous": []}

    result = await handle(
        {
            "applicant": sample_applicants["정유민"].model_dump(mode="json"),
            "posting": sample_posting.model_dump(mode="json"),
            "analysis": {**analysis, "agent": "Application Agent", "stub": False},
            "interview": interview,
            "company": None,
            "focus": None,
        }
    )

    assert [question["text"] for question in result["questions"]] == [
        "1분 자기소개 부탁드립니다.",
        "결제 승인 API에서 맡은 역할을 말해 주세요.",
    ]
    assert all(question["reason"] == "생성 시 선택한 근거" for question in result["questions"])
    assert received[0]["applicant"].info.name == "정유민"
    assert received[0]["focus"] is None and received[0]["company"] is None


async def test_interview_analyze_saves_through_the_route_function(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[InterviewAnalysisInput] = []

    async def analyze_and_save(
        data: InterviewAnalysisInput, llm: LlmClient, session: AsyncSession
    ) -> interview.AnalyzeResult:
        received.append(data)
        return interview.AnalyzeResult(status=ProfileStatus.DONE, saved=3, dropped=0)

    monkeypatch.setattr(worker_handlers.interview, "analyze_and_save", analyze_and_save)
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["interview-analyst/analyze"]
    sample = json.loads((CONTRACT_DIR / "InterviewAnalysisInput.json").read_text(encoding="utf-8"))

    result = await handle({"input": sample})

    assert result == {"status": "DONE", "saved": 3, "dropped": 0}
    assert received[0].stage_name == "2차 면접" and received[0].previous[0].stage_name == "1차 면접"


async def test_interview_of_another_company_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    async def analyze_and_save(
        data: InterviewAnalysisInput, llm: LlmClient, session: AsyncSession
    ) -> interview.AnalyzeResult:
        raise ProfileScopeError("다른 채용의 프로필이다")

    monkeypatch.setattr(worker_handlers.interview, "analyze_and_save", analyze_and_save)
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["interview-analyst/analyze"]
    sample = json.loads((CONTRACT_DIR / "InterviewAnalysisInput.json").read_text(encoding="utf-8"))

    with pytest.raises(PermanentError):
        await handle({"input": sample})


async def test_application_worker_reads_each_document_once_and_judges_once(
    sample_applicants: dict[str, ApplicantDetail], sample_posting: PostingContent
) -> None:
    from hiremate_ai.agents.analysis.application.assess import ApplicantAssessment
    from hiremate_ai.agents.analysis.application.reading import DocumentReading
    from hiremate_ai.agents.analysis.application.verify import Verification

    llm = FakeLlm(*([yumin_script()] * 20))
    handle = job_handlers(llm, MemoryStore(), SESSIONS)["application/analyze"]
    applicant = sample_applicants["정유민"]

    await handle(payload(applicant, sample_posting, make_rubric()))

    # 모델 호출은 서류마다 한 번(추출 + 정리) + 종합 판정 한 번 + 검증 한 번이다
    readable = [document for document in applicant.documents if document.text.strip()]
    assert sum(issubclass(call.output, DocumentReading) for call in llm.calls) == len(readable)
    assert sum(call.output is ApplicantAssessment for call in llm.calls) == 1
    assert sum(call.output is Verification for call in llm.calls) == 1
    assert len(llm.calls) == len(readable) + 2


async def test_normalization_job_returns_policy_json_without_indexing() -> None:
    from hiremate_ai.agents.analysis.application.normalize import DocumentPlan

    proposal = DocumentPlan.model_validate({"title": None, "blocks": [{"type": "paragraph", "segments": ["1"]}]})
    normalizer = FakeLlm(proposal)
    general = FakeLlm()
    handlers = job_handlers(general, MemoryStore(), SESSIONS, normalization_llm_factory=lambda: normalizer)
    document_id = str(uuid4())
    result = await handlers["application/normalize"](
        {
            "companyId": str(uuid4()),
            "recruitmentId": str(uuid4()),
            "applicationId": str(uuid4()),
            "documentId": document_id,
            "revision": 1,
            "documentType": "RESUME",
            "pages": [{"number": 1, "text": "추출 내용", "issues": [], "spans": [], "imageCount": 0, "formCount": 0}],
        }
    )
    assert result["document"]["id"] == document_id
    assert result["blocks"][0]["text"] == "추출 내용"
    assert "application/index-document" in handlers
    assert len(normalizer.calls) == 1
    assert not general.calls


async def test_a_document_over_the_normalization_page_limit_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    from hiremate_ai.config import settings

    monkeypatch.setattr(settings, "normalization_max_pages", 1)
    normalizer = FakeLlm()
    handlers = job_handlers(FakeLlm(), MemoryStore(), SESSIONS, normalization_llm_factory=lambda: normalizer)
    pages: list[dict[str, object]] = [
        {"number": n, "text": "추출 내용", "issues": [], "spans": [], "imageCount": 0, "formCount": 0} for n in (1, 2)
    ]
    with pytest.raises(PermanentError, match="2쪽"):
        await handlers["application/normalize"](
            {
                "companyId": str(uuid4()),
                "recruitmentId": str(uuid4()),
                "applicationId": str(uuid4()),
                "documentId": str(uuid4()),
                "revision": 1,
                "documentType": "PORTFOLIO",
                "pages": pages,
            }
        )
    assert not normalizer.calls


async def test_normalization_that_changes_the_source_text_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    from hiremate_ai.agents.analysis.application.normalize import NormalizationIntegrityError

    async def broken(llm: Any, request: Any) -> Any:
        raise NormalizationIntegrityError(missing_chars=1, added_chars=0, segments=[3])

    monkeypatch.setattr(worker_handlers, "normalize_document", broken)
    handlers = job_handlers(FakeLlm(), MemoryStore(), SESSIONS, normalization_llm_factory=FakeLlm)
    with pytest.raises(PermanentError, match="missing=1"):
        await handlers["application/normalize"](
            {
                "companyId": str(uuid4()),
                "recruitmentId": str(uuid4()),
                "applicationId": str(uuid4()),
                "documentId": str(uuid4()),
                "revision": 1,
                "documentType": "RESUME",
                "pages": [
                    {"number": 1, "text": "추출 내용", "issues": [], "spans": [], "imageCount": 0, "formCount": 0}
                ],
            }
        )


async def test_normalization_that_left_out_most_of_the_document_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    """다시 물어도 반 넘게 빠진 답은 같은 입력에 같은 답이라 작업 재시도로 모델을 또 부르지 않는다."""
    from hiremate_ai.agents.analysis.application.normalize import NormalizationCoverageError

    async def broken(llm: Any, request: Any) -> Any:
        raise NormalizationCoverageError("정제 구조가 원문 조각의 절반 넘게 빠뜨렸다")

    monkeypatch.setattr(worker_handlers, "normalize_document", broken)
    handlers = job_handlers(FakeLlm(), MemoryStore(), SESSIONS, normalization_llm_factory=FakeLlm)
    with pytest.raises(PermanentError, match="절반"):
        await handlers["application/normalize"](
            {
                "companyId": str(uuid4()),
                "recruitmentId": str(uuid4()),
                "applicationId": str(uuid4()),
                "documentId": str(uuid4()),
                "revision": 1,
                "documentType": "RESUME",
                "pages": [
                    {"number": 1, "text": "추출 내용", "issues": [], "spans": [], "imageCount": 0, "formCount": 0}
                ],
            }
        )


async def test_intake_read_returns_the_reading_without_logging_bodies(
    sample_applicants: dict[str, ApplicantDetail],
) -> None:
    resume = next(document.text for document in sample_applicants["정유민"].documents if document.type == "RESUME")

    def fill(call: LlmCall) -> Fill:
        # 지원자가 제출하기 전 파일이라 호출 로그에 본문을 남기지 않는다
        assert bodiless(CallRecord(call.agent, "m", "OK", call.system, call.user, None, None, None, None, 0)).user == ""
        return Fill(
            careers=[
                CareerFill(
                    company="한빛카드 결제플랫폼팀", period="2022.03 ~ 현재", blocks=[3], lines=[LineFill(blocks=[4])]
                )
            ]
        )

    llm = FakeLlm(fill)
    handlers = intake_handlers(llm, normalization_llm_factory=lambda: FakeLlm())
    payload = {
        "readingId": str(uuid4()),
        "companyId": str(uuid4()),
        "recruitmentId": str(uuid4()),
        "blind": False,
        "form": {
            "sections": [{"kind": "CAREER", "enabled": True, "required": True, "skills": False}],
            "files": "OPTIONAL",
            "questions": [],
        },
        "documents": [{"type": "RESUME", "pages": [{"number": 1, "text": resume}]}],
    }

    result = await handlers["intake/read"](payload)

    assert result["documents"] == [{"type": "RESUME", "pages": 1, "read": True}]
    (career,) = result["slots"]["careers"]
    assert (career["company"], career["start"], career["current"]) == ("한빛카드 결제플랫폼팀", "2022.03", True)
    assert career["source"] == {"kind": "RESUME", "pages": [1]}
    assert result["doubts"] == []


async def test_intake_read_with_a_broken_payload_is_permanent() -> None:
    with pytest.raises(PermanentError):
        await intake_handlers(FakeLlm())["intake/read"]({"readingId": "x"})


async def test_intake_read_reports_cards_of_each_file_before_the_last(
    sample_applicants: dict[str, ApplicantDetail],
) -> None:
    resume = next(document.text for document in sample_applicants["정유민"].documents if document.type == "RESUME")
    llm = FakeLlm(
        Fill(
            careers=[
                CareerFill(
                    company="한빛카드 결제플랫폼팀", period="2022.03 ~ 현재", blocks=[3], lines=[LineFill(blocks=[4])]
                )
            ]
        ),
        Fill(),
    )
    reported: list[tuple[str, str, dict[str, Any]]] = []

    async def progress(job_type: str, target: str, result: dict[str, Any]) -> None:
        reported.append((job_type, target, result))

    handlers = intake_handlers(llm, normalization_llm_factory=lambda: FakeLlm(), progress=progress)
    reading_id = str(uuid4())
    payload = {
        "readingId": reading_id,
        "companyId": str(uuid4()),
        "recruitmentId": str(uuid4()),
        "blind": False,
        "form": {
            "sections": [{"kind": "CAREER", "enabled": True, "required": True, "skills": False}],
            "files": "OPTIONAL",
            "questions": [],
        },
        "documents": [
            {"type": "RESUME", "pages": [{"number": 1, "text": resume}]},
            {"type": "PORTFOLIO", "pages": [{"number": 1, "text": "포트폴리오 소개"}]},
        ],
    }

    result = await handlers["intake/read"](payload)

    # 이력서를 다 읽었을 때 한 번 알리고, 마지막 파일(포트폴리오) 뒤에는 결과로 끝낸다
    ((job_type, target, partial),) = reported
    assert (job_type, target) == ("intake/read", reading_id)
    assert partial["documents"] == [{"type": "RESUME", "pages": 1, "read": True}]
    assert [career["company"] for career in partial["slots"]["careers"]] == ["한빛카드 결제플랫폼팀"]
    assert partial["doubts"] == []
    assert len(result["documents"]) == 2


async def test_intake_read_passes_the_markdown_reader() -> None:
    contents: list[bytes] = []

    async def markdown(content: bytes) -> list[tuple[int, str]]:
        contents.append(content)
        return [(1, "# 별빛")]

    handlers = intake_handlers(FakeLlm(Fill()), markdown=markdown)
    payload = {
        "readingId": str(uuid4()),
        "companyId": str(uuid4()),
        "recruitmentId": str(uuid4()),
        "blind": False,
        "form": {"sections": [], "files": "OPTIONAL", "questions": []},
        "documents": [{"type": "PORTFOLIO", "pages": [{"number": 1, "text": "별빛"}], "content": "JVBERi0="}],
    }

    await handlers["intake/read"](payload)

    assert contents == [b"%PDF-"]


TRANSCRIBE_JSON: dict[str, Any] = json.loads(
    (CONTRACT_DIR / "DocumentTranscribeRequest.json").read_text(encoding="utf-8")
)


async def test_application_transcribe_reads_each_page_without_logging_bodies() -> None:
    logged: list[str] = []

    async def read(content: bytes, number: int, source: str, kind: str) -> PageRead:
        record = CallRecord("intake.page", "model", "OK", "지시문", "입력", {}, None, None, None, 1)
        logged.append(bodiless(record).system)
        return PageRead([PageBlock(f"{number}쪽 글")], True)

    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS, page_reader=read)["application/transcribe"]

    result = await handle(TRANSCRIBE_JSON)

    (document,) = result["documents"]
    assert document["documentId"] == TRANSCRIBE_JSON["documents"][0]["documentId"]
    assert document["pages"] == [{"number": 1, "text": "1쪽 글"}, {"number": 2, "text": "2쪽 글"}]
    assert logged == ["", ""]


async def test_application_transcribe_without_a_page_reader_is_permanent() -> None:
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["application/transcribe"]

    with pytest.raises(PermanentError):
        await handle(TRANSCRIBE_JSON)


async def test_application_transcribe_hides_the_file_of_a_broken_payload() -> None:
    handle = job_handlers(FakeLlm(), MemoryStore(), SESSIONS)["application/transcribe"]

    with pytest.raises(PermanentError) as raised:
        await handle({"documents": [{"documentId": "x", "content": "비밀 원본"}]})
    assert "비밀 원본" not in str(raised.value)
