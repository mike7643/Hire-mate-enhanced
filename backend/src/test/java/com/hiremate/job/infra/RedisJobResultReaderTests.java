package com.hiremate.job.infra;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.hiremate.IntegrationTest;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import com.hiremate.job.application.JobResultPublisher;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.domain.Range;
import org.springframework.data.redis.connection.stream.StreamRecords;
import org.springframework.data.redis.core.StringRedisTemplate;
import tools.jackson.databind.json.JsonMapper;

/** 기록하지 못하고 남은 결과를 다른 서버가 이어받는지, 계속 실패하는 결과를 버리는지 실제 Redis로 확인한다. */
class RedisJobResultReaderTests extends IntegrationTest {

    private static final int MAX_DELIVERIES = 3;

    @Autowired
    private StringRedisTemplate redis;

    @Autowired
    private JsonMapper json;

    private final String stream = "test:jobs:" + UUID.randomUUID();
    private final String resultStream = stream + ":results";

    @Test
    @DisplayName("이름이 바뀐 서버가 예전 이름으로 읽고 기록하지 못한 결과를 가져와 기록한다")
    void takesOverResultsReadUnderAnotherName() {
        JobResult result = add(JobStatus.DONE);
        JobResultPublisher failing = mock(JobResultPublisher.class);
        doThrow(new IllegalStateException("db down")).when(failing).publish(any());
        reader("backend-old", failing).readNew();
        assertThat(pending()).isEqualTo(1);

        JobResultPublisher working = mock(JobResultPublisher.class);
        reader("backend-new", working).readPending();

        verify(working).publish(result);
        assertThat(pending()).isZero();
        assertThat(redis.opsForStream().range(resultStream, Range.unbounded())).isEmpty();
        assertThat(isOpen(result)).isFalse();
    }

    @Test
    @DisplayName("정한 횟수만큼 읽고도 기록하지 못한 결과는 작업 실패로 알리고 버린 결과 스트림으로 옮긴다")
    void givesUpResultsThatNeverRecord() {
        JobResult result = add(JobStatus.DONE);
        JobResultPublisher publisher = mock(JobResultPublisher.class);
        doThrow(new IllegalStateException("bad result")).when(publisher).publish(result);
        RedisJobResultReader reader = reader("backend", publisher);

        reader.readNew();
        for (int read = 1; read < MAX_DELIVERIES; read++) {
            reader.readPending();
        }
        assertThat(pending()).isEqualTo(1);
        verify(publisher, times(MAX_DELIVERIES)).publish(result);

        reader.readPending();

        ArgumentCaptor<JobResult> published = ArgumentCaptor.forClass(JobResult.class);
        verify(publisher, times(MAX_DELIVERIES + 1)).publish(published.capture());
        assertThat(published.getValue().jobId()).isEqualTo(result.jobId());
        assertThat(published.getValue().status()).isEqualTo(JobStatus.FAILED);
        assertThat(pending()).isZero();
        assertThat(redis.opsForStream().range(resultStream, Range.unbounded())).isEmpty();
        assertThat(redis.opsForStream().range(resultStream + ":dead", Range.unbounded())).singleElement()
                .satisfies(record -> assertThat(String.valueOf(record.getValue().get("result")))
                        .contains(result.jobId().toString()));
        assertThat(isOpen(result)).isFalse();
    }

    @Test
    @DisplayName("방금 읽어 처리 중일 수 있는 결과는 재시도 간격이 지나기 전에 가져오지 않는다")
    void leavesResultsThatWereJustRead() {
        JobResult result = add(JobStatus.DONE);
        JobResultPublisher failing = mock(JobResultPublisher.class);
        doThrow(new IllegalStateException("db down")).when(failing).publish(any());
        reader("backend-a", failing).readNew();

        JobResultPublisher other = mock(JobResultPublisher.class);
        new RedisJobResultReader(redis, json, other, stream, resultStream, "backend", "backend-b",
                Duration.ofMinutes(1), MAX_DELIVERIES).readPending();

        verify(other, times(0)).publish(any());
        assertThat(pending()).isEqualTo(1);
        assertThat(isOpen(result)).isTrue();
    }

    private RedisJobResultReader reader(String consumer, JobResultPublisher publisher) {
        return new RedisJobResultReader(redis, json, publisher, stream, resultStream, "backend", consumer,
                Duration.ZERO, MAX_DELIVERIES);
    }

    private JobResult add(JobStatus status) {
        JobResult result = new JobResult(UUID.randomUUID(), "echo/run", UUID.randomUUID().toString(), status,
                json.valueToTree(Map.of("echo", "지원서")), null);
        redis.opsForStream().add(StreamRecords.string(Map.of("result", json.writeValueAsString(result)))
                .withStreamKey(resultStream));
        redis.opsForHash().put(RedisJobStreams.openJobs(stream),
                RedisJobStreams.openKey(result.type(), result.target()), result.jobId().toString());
        return result;
    }

    private long pending() {
        return redis.opsForStream().pending(resultStream, "backend").getTotalPendingMessages();
    }

    private boolean isOpen(JobResult result) {
        return redis.opsForHash().hasKey(RedisJobStreams.openJobs(stream),
                RedisJobStreams.openKey(result.type(), result.target()));
    }
}
