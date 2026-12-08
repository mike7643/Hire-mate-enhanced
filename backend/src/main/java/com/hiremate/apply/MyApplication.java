package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.List;

/**
 * 지원자 본인이 다시 연 지원서. 지원자가 낸 것과 고칠 수 있는지만 보이고, 분석 결과나 전형 결과는 주지 않는다.
 * lock은 고칠 수 없는 이유다: CLOSED(접수 마감), IN_PROGRESS(전형 시작). 고칠 수 있으면 null이다.
 */
public record MyApplication(int applicationNo, String name, String email, String phone, Instant submittedAt,
        @Schema(nullable = true, requiredMode = Schema.RequiredMode.REQUIRED) Instant revisedAt,
        ApplicationContent content, List<SubmittedFile> files, Instant closeAt, boolean editable,
        @Schema(nullable = true, requiredMode = Schema.RequiredMode.REQUIRED) Lock lock) {

    public enum Lock {
        CLOSED,
        IN_PROGRESS
    }

    /** 지원서와 함께 올린 원본 파일. 이력서와 포트폴리오만 있다. */
    public record SubmittedFile(DocumentType type, String fileName) {
    }
}
