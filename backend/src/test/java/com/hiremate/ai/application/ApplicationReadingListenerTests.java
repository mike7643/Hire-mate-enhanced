package com.hiremate.ai.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.IntakeReading;
import com.hiremate.job.JobFinished;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import tools.jackson.databind.json.JsonMapper;

@ExtendWith(OutputCaptureExtension.class)
class ApplicationReadingListenerTests {

    private static final String FILE_LINE = "커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.";

    private final ApplicationReadingService readings = mock(ApplicationReadingService.class);
    private final JsonMapper json = JsonMapper.builder().build();
    private final ApplicationReadingListener listener = new ApplicationReadingListener(readings, json);

    @Test
    void doneResultCompletesReading() {
        UUID readingId = UUID.randomUUID();
        UUID jobId = UUID.randomUUID();
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(), JobStatus.DONE,
                json.valueToTree(Map.of("documents", List.of(Map.of("type", "RESUME", "pages", 2, "read", true)),
                        "slots", Map.of("careers", List.of()), "doubts", List.of(Map.of("id", "d1")))), null)));

        verify(readings).complete(eq(readingId), eq(jobId), any());
    }

    @Test
    void failedOrUnreadableResultFailsReading() {
        UUID readingId = UUID.randomUUID();
        UUID jobId = UUID.randomUUID();
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(),
                JobStatus.FAILED, null, "boom")));
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(), JobStatus.DONE,
                json.valueToTree(Map.of("documents", "not a list")), null)));

        verify(readings, org.mockito.Mockito.times(2)).fail(readingId, jobId);
    }

    @Test
    void doneResultKeepsFileTexts() {
        UUID readingId = UUID.randomUUID();
        UUID jobId = UUID.randomUUID();
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(), JobStatus.DONE,
                json.valueToTree(Map.of("documents", List.of(), "texts", List.of(Map.of("type", "PORTFOLIO",
                        "pages", List.of(Map.of("number", 4, "text", FILE_LINE)))))), null)));

        ArgumentCaptor<IntakeReading> result = ArgumentCaptor.forClass(IntakeReading.class);
        verify(readings).complete(eq(readingId), eq(jobId), result.capture());
        assertThat(result.getValue().texts()).singleElement().satisfies(text -> {
            assertThat(text.type().name()).isEqualTo("PORTFOLIO");
            assertThat(text.pages()).containsExactly(new IntakeReading.PageText(4, FILE_LINE));
        });
    }

    @Test
    void unreadableResultDoesNotLogFileText(CapturedOutput output) {
        UUID readingId = UUID.randomUUID();
        UUID jobId = UUID.randomUUID();
        // 파일 글이 다른 형식의 칸에 들어와 읽지 못한 결과. 오류 글에 값이 실리지 않아야 한다
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(), JobStatus.DONE,
                json.valueToTree(Map.of("texts", List.of(Map.of("type", FILE_LINE, "pages", List.of())))), null)));
        listener.on(new JobFinished(new JobResult(jobId, IntakeAgent.READ_JOB, readingId.toString(), JobStatus.DONE,
                json.valueToTree(Map.of("texts", List.of(Map.of("type", "PORTFOLIO", "pages",
                        List.of(Map.of("number", FILE_LINE, "text", "x")))))), null)));

        verify(readings, times(2)).fail(readingId, jobId);
        assertThat(output).contains("returned an unreadable result").doesNotContain(FILE_LINE);
    }

    @Test
    void ignoresOtherJobs() {
        listener.on(new JobFinished(new JobResult(UUID.randomUUID(), "application/normalize",
                UUID.randomUUID().toString(), JobStatus.DONE, json.valueToTree(Map.of()), null)));

        verify(readings, never()).complete(any(), any(), any());
        verify(readings, never()).fail(any(), any());
    }
}
