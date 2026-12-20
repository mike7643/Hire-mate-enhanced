package com.hiremate.apply.domain;

import com.hiremate.apply.AnalysisStatus;
import java.time.Instant;
import java.util.UUID;

/**
 * 지원자 목록에 쓰는 지원서의 열. 채용의 지원자 전원을 읽을 때 제출한 카드와 쪽 문서(content)까지 읽지 않게 한다.
 * 줄바꿈으로 이은 값은 {@link JobApplication}의 정적 메서드로 나눈다.
 */
public record ApplicantSummary(UUID id, UUID recruitmentId, int applicationNo, String name, String email,
        Integer careerYears, String lastCompany, String qualificationShortfalls, AnalysisStatus analysisStatus,
        Instant submittedAt, String criterionMarks, String highTalents, String midTalents) {
}
