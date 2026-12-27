package com.hiremate.ai.application;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.hiremate.apply.ApplicantDocument;
import com.hiremate.company.CompanyProfile;
import com.hiremate.interview.InterviewView;
import com.hiremate.posting.PostingContent;
import com.hiremate.recruit.StageStatus;
import com.hiremate.recruit.StageType;
import com.hiremate.screening.CandidateRow;
import io.swagger.v3.oas.annotations.media.Schema;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Root Agent가 받는 요청 범위: 현재 채용 · 전형 + 대상(@멘션 · 체크한 지원자) + 질문 (기획 v7 §10).
 *
 * @param recruitmentId 조회 범위. ai 서버의 도구가 지원자 프로필을 이 채용 안에서만 찾는다
 * @param threadId 대화방. 기업 · 전형 · 탭으로 만든다 (기업:전형:탭). 같은 기업 담당자가 함께 쓰고 탭을 지울 때 지운다
 * @param selectable 선택 지원자를 바꿀 수 있는가. 진행 중인 전형만 true다
 * @param stages 채용의 전형 전체를 순서대로. 현재 전형도 들어 있다. 아직 진행하지 않은 전형의 자료를 없는 자료와 나눈다
 * @param candidates 전형의 지원자. 서류를 읽지 못했다는 표시(unreadable)는 화면에만 쓰고 ai 서버에 보내지 않는다
 * @param interviews 면접 전형이면 지원자별 현재 · 이전 면접 질문과 답변, 아니면 비어 있다
 * @param assessments 평가 전형이면 지원자별 영역 점수 · 등급, 아니면 비어 있다. 총점은 candidates의 score다
 * @param asker 질문한 담당자. ai 서버가 대화방 턴에 남긴다
 * @param interviewer 면접관 모드의 Chat인가. 면접관이 배정된 지원자만 들어 있고, 선택 지원자를 바꿀 수 없다
 * @param tabs 전형의 HR 공유 탭과 탭마다의 선택 지원자. 현재 탭도 들어 있다. 면접관 모드에서는 비어 있다
 */
public record ChatContext(UUID stageId, UUID recruitmentId, String threadId, String stageName, boolean selectable,
        StageType stageType,
        List<Stage> stages,
        @JsonIgnoreProperties("unreadable") List<CandidateRow> candidates,
        Map<UUID, List<ApplicantDocument>> documents,
        Map<UUID, InterviewView> interviews, List<UUID> mentions, List<UUID> checked, CompanyProfile company,
        PostingContent posting, String message,
        Map<UUID, List<InterviewerMemo>> interviewerMemos, Map<UUID, Assessment> assessments,
        @Schema(nullable = true) ChatAsker asker, boolean interviewer, List<Tab> tabs) {

    public ChatContext(UUID stageId, UUID recruitmentId, String threadId, String stageName, boolean selectable,
            StageType stageType, List<Stage> stages, List<CandidateRow> candidates,
            Map<UUID, List<ApplicantDocument>> documents, Map<UUID, InterviewView> interviews, List<UUID> mentions,
            List<UUID> checked, CompanyProfile company, PostingContent posting, String message,
            Map<UUID, List<InterviewerMemo>> interviewerMemos, Map<UUID, Assessment> assessments, ChatAsker asker,
            boolean interviewer) {
        this(stageId, recruitmentId, threadId, stageName, selectable, stageType, stages, candidates, documents,
                interviews, mentions, checked, company, posting, message, interviewerMemos, assessments, asker,
                interviewer, List.of());
    }

    public ChatContext(UUID stageId, UUID recruitmentId, String threadId, String stageName, boolean selectable,
            StageType stageType, List<Stage> stages, List<CandidateRow> candidates,
            Map<UUID, List<ApplicantDocument>> documents, Map<UUID, InterviewView> interviews, List<UUID> mentions,
            List<UUID> checked, CompanyProfile company, PostingContent posting, String message,
            Map<UUID, List<InterviewerMemo>> interviewerMemos, Map<UUID, Assessment> assessments, ChatAsker asker) {
        this(stageId, recruitmentId, threadId, stageName, selectable, stageType, stages, candidates, documents,
                interviews, mentions, checked, company, posting, message, interviewerMemos, assessments, asker,
                false);
    }

    public ChatContext(UUID stageId, UUID recruitmentId, String threadId, String stageName, boolean selectable,
            StageType stageType, List<Stage> stages, List<CandidateRow> candidates,
            Map<UUID, List<ApplicantDocument>> documents, Map<UUID, InterviewView> interviews, List<UUID> mentions,
            List<UUID> checked, CompanyProfile company, PostingContent posting, String message) {
        this(stageId, recruitmentId, threadId, stageName, selectable, stageType, stages, candidates,
                documents, interviews, mentions, checked, company, posting, message, Map.of(), Map.of(), null);
    }

    /** 평가 전형 결과 한 명분. 영역 이름을 키로 쓰고, 점수가 없는 영역은 null이다. */
    public record Assessment(Map<String, BigDecimal> areas, @Schema(nullable = true) String grade) {
    }

    /**
     * 전형 화면의 탭 하나와 그 탭의 선택 지원자.
     *
     * @param current 이 Chat을 연 탭인가
     * @param applicationIds 탭의 선택 지원자. 선택한 순서이고 결정한 지원자는 빠진다
     */
    public record Tab(UUID id, String name, boolean current, List<UUID> applicationIds) {
    }

    /** 채용의 전형 하나. */
    public record Stage(UUID id, String name, StageType type, StageStatus status) {
    }
}
