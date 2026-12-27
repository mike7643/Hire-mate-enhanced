import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from hiremate_ai.agents.analysis.application.types import ApplicationAnalysis, ScreeningRubric
from hiremate_ai.agents.analysis.interview import InterviewAnalysisInput
from hiremate_ai.agents.analysis.interview.router import InterviewAnalysis
from hiremate_ai.agents.generation.interview.router import QuestionsRequest
from hiremate_ai.agents.generation.interview.types import (
    CitedQuestionDraft,
    FollowUpsRequest,
    InterviewFollowUps,
    InterviewQuestionDraft,
)
from hiremate_ai.agents.generation.posting.poster import PosterDesign, PosterProposal, PosterTurn
from hiremate_ai.agents.generation.posting.types import NcsSource, PostingDraftContext, PostingFocus, PostingSuggestion
from hiremate_ai.agents.generation.report import ComposedReport, ReportBundle
from hiremate_ai.agents.intake.types import (
    DocumentTranscribeRequest,
    DocumentTranscript,
    IntakeReading,
    IntakeReadRequest,
    IntakeTurnRequest,
    IntakeTurnResult,
)
from hiremate_ai.agents.root.types import ChatApplied, ChatContext, ChatHistoryTurn, ChatPlan, ChatStatus
from hiremate_ai.api.profile import CandidateProfileView
from hiremate_ai.contract import (
    ApplicantDetail,
    CandidateAnalysis,
    CompanyFactors,
    CompanyProfile,
    DocumentIndexRequest,
    DocumentIndexResult,
    DocumentNormalizationRequest,
    FeatureLabels,
    InterviewerMemo,
    InterviewView,
    Job,
    JobResult,
    NormalizedDocument,
    PostingContent,
    RubricDrafts,
    TalentFit,
    TalentFitRequest,
)

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contract"

# 샘플 파일 이름 → 타입. backend의 ContractSampleTests.SAMPLES와 같게 유지한다.
SAMPLES: dict[str, type[BaseModel]] = {
    "ApplicantDetail": ApplicantDetail,
    "ApplicationAnalysis": ApplicationAnalysis,
    "CandidateAnalysis": CandidateAnalysis,
    "CandidateProfileView": CandidateProfileView,
    "ChatApplied": ChatApplied,
    "ChatContext": ChatContext,
    "ChatHistoryTurn": ChatHistoryTurn,
    "ChatPlan": ChatPlan,
    "ChatStatus": ChatStatus,
    "CompanyProfile": CompanyProfile,
    "DocumentIndexRequest": DocumentIndexRequest,
    "DocumentIndexResult": DocumentIndexResult,
    "DocumentNormalizationRequest": DocumentNormalizationRequest,
    "NormalizedDocument": NormalizedDocument,
    "ComposedReport": ComposedReport,
    "FeatureLabels": FeatureLabels,
    "CompanyFactors": CompanyFactors,
    "InterviewAnalysis": InterviewAnalysis,
    "InterviewView": InterviewView,
    "InterviewFollowUps": InterviewFollowUps,
    "InterviewFollowUpsRequest": FollowUpsRequest,
    "InterviewQuestionDraft": InterviewQuestionDraft,
    "CitedQuestionDraft": CitedQuestionDraft,
    "InterviewerMemo": InterviewerMemo,
    "InterviewAnalysisInput": InterviewAnalysisInput,
    "InterviewQuestionsRequest": QuestionsRequest,
    "DocumentTranscribeRequest": DocumentTranscribeRequest,
    "DocumentTranscript": DocumentTranscript,
    "IntakeReading": IntakeReading,
    "IntakeReadRequest": IntakeReadRequest,
    "IntakeTurnRequest": IntakeTurnRequest,
    "IntakeTurnResult": IntakeTurnResult,
    "Job": Job,
    "JobResult": JobResult,
    "NcsSource": NcsSource,
    "PostingContent": PostingContent,
    "PosterDesign": PosterDesign,
    "PosterProposal": PosterProposal,
    "PosterTurn": PosterTurn,
    "PostingDraftContext": PostingDraftContext,
    "PostingFocus": PostingFocus,
    "PostingSuggestion": PostingSuggestion,
    "ReportBundle": ReportBundle,
    "RubricDrafts": RubricDrafts,
    "ScreeningRubric": ScreeningRubric,
    "TalentFit": TalentFit,
    "TalentFitRequest": TalentFitRequest,
}


def test_every_sample_has_a_type() -> None:
    files = {path.stem for path in CONTRACT_DIR.glob("*.json")}

    assert files == set(SAMPLES)


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_sample_round_trip(name: str) -> None:
    sample = json.loads((CONTRACT_DIR / f"{name}.json").read_text(encoding="utf-8"))

    model = SAMPLES[name].model_validate(sample)

    assert model.model_dump(mode="json") == sample


def test_content_without_new_sections_reads_empty() -> None:
    from hiremate_ai.contract import ApplicationContent

    content = ApplicationContent.model_validate({"careers": []})
    assert (content.activities, content.languages) == ([], [])
