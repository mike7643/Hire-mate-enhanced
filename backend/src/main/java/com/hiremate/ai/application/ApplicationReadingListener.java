package com.hiremate.ai.application;

import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.IntakeReading;
import com.hiremate.job.JobFinished;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.modulith.events.ApplicationModuleListener;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

/** AI 워커가 끝낸 제출 전 파일 읽기(intake/read)를 기록한다. 읽지 못했으면 실패로 두고, 지원자는 대화나 직접 입력으로 채운다. */
@Component
class ApplicationReadingListener {

    private static final Logger log = LoggerFactory.getLogger(ApplicationReadingListener.class);

    private final ApplicationReadingService readings;
    private final JsonMapper json;

    ApplicationReadingListener(ApplicationReadingService readings, JsonMapper json) {
        this.readings = readings;
        this.json = json;
    }

    @ApplicationModuleListener
    void on(JobFinished event) {
        JobResult result = event.result();
        if (!IntakeAgent.READ_JOB.equals(result.type())) {
            return;
        }
        UUID readingId;
        try {
            readingId = UUID.fromString(result.target());
        } catch (IllegalArgumentException | NullPointerException exception) {
            log.warn("File reading result has an invalid target");
            return;
        }
        if (result.status() != JobStatus.DONE || result.result() == null) {
            log.warn("File reading {} failed: {}", readingId, result.error());
            readings.fail(readingId, result.jobId());
            return;
        }
        try {
            readings.complete(readingId, result.jobId(), json.treeToValue(result.result(), IntakeReading.class));
        } catch (JacksonException | IllegalArgumentException exception) {
            // 오류 글에는 읽지 못한 값이 실린다. 결과에는 파일 글이 있으니 예외 종류와 JSON 위치만 남긴다
            String where = exception instanceof JacksonException jackson ? jackson.getPathReference() : "";
            log.warn("File reading {} returned an unreadable result: {} at {}", readingId,
                    exception.getClass().getSimpleName(), where);
            readings.fail(readingId, result.jobId());
        }
    }
}
