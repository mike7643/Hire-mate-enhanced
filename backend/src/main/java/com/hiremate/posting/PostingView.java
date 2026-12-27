package com.hiremate.posting;

import com.hiremate.company.AreaLevels;
import com.hiremate.company.AreaWeights;
import com.hiremate.company.ImportanceMarks;
import com.hiremate.recruit.RecruitmentStatus;
import com.hiremate.recruit.StageIcon;
import com.hiremate.recruit.StageStatus;
import com.hiremate.recruit.StageType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * 공고 편집 화면에 필요한 공고 전체. applicationForm이 null이면 지금까지의 PDF 지원서를 쓰는 공고다.
 * criteriaConfirmed는 자격요건 · 우대사항의 모든 줄에 담당자가 확인한 판정 기준이 있는지다. false면 게시할 수 없다.
 */
public record PostingView(UUID postingId, UUID recruitmentId, String companyName, RecruitmentStatus status,
        PostingContent content, List<String> notices, List<PostingStage> stages, List<RequiredDocument> documents,
        @Schema(nullable = true) Instant openAt, @Schema(nullable = true) Instant closeAt,
        @Schema(nullable = true) Instant publishedAt, @Schema(nullable = true) Instant closedAt,
        @Schema(nullable = true) PostingSuggestionView suggestion,
        @Schema(nullable = true) PosterDesign poster, RequiredCriteria required,
        @Schema(nullable = true) ApplicationFormSpec applicationForm,
        @Schema(nullable = true) EvaluationView evaluation, boolean criteriaConfirmed) {

    /**
     * 서류 평가 비중과 중요도. 중요도가 생기기 전에 게시한 공고면 evaluation 자체가 null이다.
     *
     * @param levels 이 공고의 영역 비중. null이면 회사 설정(companyLevels)을 따르는 작성 중 공고이거나, 퍼센트로 게시한 예전 공고다
     * @param areas 세 단계가 생기기 전에 게시한 공고가 고정한 퍼센트. 그 밖의 공고는 null이다
     */
    public record EvaluationView(@Schema(nullable = true) AreaLevels levels, AreaLevels companyLevels,
            ImportanceMarks qualifications, ImportanceMarks preferred, @Schema(nullable = true) AreaWeights areas) {
    }

    /** status는 전형 진행 상태다. 수정안의 단계는 아직 전형이 없어 null이다. */
    public record PostingStage(UUID id, String name, StageType type, @Schema(nullable = true) StageStatus status,
            @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) StageIcon icon) {
    }

    /** 적용 전 수정안. 바꾼 칸만 값이 있다. */
    public record PostingSuggestionView(PostingContent content, @Schema(nullable = true) List<PostingStage> stages,
            @Schema(nullable = true) List<RequiredDocument> documents, List<String> changedFields) {
    }
}
