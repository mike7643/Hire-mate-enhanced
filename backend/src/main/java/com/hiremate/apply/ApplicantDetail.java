package com.hiremate.apply;

import io.swagger.v3.oas.annotations.media.Schema;
import java.util.List;

/**
 * 지원자 카드에 필요한 지원서 전체. content는 지원자가 검토하고 고쳐서 제출한 공통 칸 지원서로, 서류 본문과 같은 규칙으로
 * 가린 사본이다. PDF 지원서는 null이다.
 */
public record ApplicantDetail(ApplicantInfo info, String phone, @Schema(nullable = true) String certificates,
        List<ApplicantDocument> documents, @Schema(nullable = true) ApplicationContent content) {
}
