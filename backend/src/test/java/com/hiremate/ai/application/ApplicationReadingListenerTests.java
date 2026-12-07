package com.hiremate.ai.application;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.job.JobFinished;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class ApplicationReadingListenerTests {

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
    void ignoresOtherJobs() {
        listener.on(new JobFinished(new JobResult(UUID.randomUUID(), "application/normalize",
                UUID.randomUUID().toString(), JobStatus.DONE, json.valueToTree(Map.of()), null)));

        verify(readings, never()).complete(any(), any(), any());
        verify(readings, never()).fail(any(), any());
    }
}
