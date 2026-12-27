package com.hiremate.screening;

import com.hiremate.company.AreaLevels;
import com.hiremate.company.AreaWeights;
import com.hiremate.recruit.RecruitmentStatus;
import com.hiremate.recruit.StageIcon;
import com.hiremate.recruit.StageStatus;
import com.hiremate.recruit.StageType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * 전형 화면 위쪽(Workflow Stepper · Stage 바)에 필요한 정보.
 *
 * @param levels 전체 지원자를 세우는 영역 비중. 게시할 때 고정한 값이다. 서류 전형이 아니거나 세 단계가 생기기 전에 게시한 공고면 null이다
 * @param weights 세 단계가 생기기 전에 게시한 공고가 고정한 퍼센트. 그 밖에는 null이다. 둘 다 null이면 비중 없이 세우는 공고다
 */
public record StageOverview(UUID stageId, String name, StageType type, StageStatus status, boolean last,
        UUID recruitmentId, String recruitmentTitle, RecruitmentStatus recruitmentStatus, UUID postingId,
        long applicantCount, List<StageStep> steps, DecisionCounts counts, boolean hasScores,
        @Schema(nullable = true) Instant confirmedAt, @Schema(nullable = true) String confirmedByName,
        long undecidedAtConfirm, @Schema(nullable = true) AreaLevels levels,
        @Schema(nullable = true) AreaWeights weights) {

    /** Stepper의 전형 한 칸. 시작하지 않은 전형은 대상 인원이 없다. */
    public record StageStep(UUID stageId, String name, StageType type, StageStatus status,
            @Schema(nullable = true) Long targetCount,
            @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) StageIcon icon) {
    }

    public record DecisionCounts(long pending, long pass, long fail, long total) {
    }
}
