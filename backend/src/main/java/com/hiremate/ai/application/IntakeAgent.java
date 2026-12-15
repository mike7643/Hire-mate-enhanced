package com.hiremate.ai.application;

import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.IntakeReadRequest;
import com.hiremate.apply.IntakeReading;
import com.hiremate.apply.IntakeSlots;
import java.util.List;
import java.util.UUID;

/**
 * Intake Agent. 지원자가 제출 전에 올린 이력서 · 포트폴리오를 읽어 지원서 칸을 채우고, 확인 대화로 지원자가 칸을 확인하고
 * 고치게 돕는다. 지원서를 제출하거나 채용 상태를 바꾸지 않는다.
 */
public interface IntakeAgent {

    String READ_JOB = ApplicationReadingService.JOB;

    /** 파일 읽기를 맡긴다. 워커에 맡겼으면 작업 ID만, 바로 읽었으면 결과만 있다. */
    Reading read(IntakeReadRequest request);

    /**
     * 확인 대화 한 번.
     *
     * @param session 지원서를 쓰는 화면 하나의 대화 ID. ai 서버는 이 ID로 대화를 이어 간다
     * @param slots 화면의 지금 칸
     * @param answers 화면의 지금 회사 문항 답
     * @param texts 이 지원서의 읽기 기록에 남은 쪽별 파일 글. 파일에서 다시 찾을 때 쓴다. 읽기가 없으면 빈 목록이다
     * @param progress 처리 중 단계를 화면에 알린다. 화면 연결이 끊기면 UncheckedIOException으로 멈춘다
     */
    IntakeTurnResult turn(String session, IntakePosting posting, IntakeSlots slots, List<IntakeAnswer> answers,
            IntakeInput input, List<IntakeReading.FileText> texts, ChatProgress progress);

    record Reading(UUID jobId, IntakeReading result) {
    }
}
