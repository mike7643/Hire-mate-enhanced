package com.hiremate.apply;

import java.util.UUID;

/**
 * 지원자가 고친 공통 칸 지원서. 파일은 새로 올렸을 때만 원본을 바꾸고, 없으면 먼저 올린 원본을 그대로 둔다.
 * 이름 · 연락처 · 사진 · 동의는 고치지 않는다. readingId는 새로 올린 파일을 AI가 읽은 기록이다.
 */
public record ApplicationRevision(ApplicationContent content, ApplicationForm.Upload resume,
        ApplicationForm.Upload portfolio, ApplicationForm.Upload experience, UUID readingId) {
}
