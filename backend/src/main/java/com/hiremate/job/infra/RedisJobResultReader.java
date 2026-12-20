package com.hiremate.job.infra;

import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import com.hiremate.job.application.JobResultPublisher;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.domain.Range;
import org.springframework.data.redis.connection.stream.Consumer;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.PendingMessage;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.connection.stream.StreamReadOptions;
import org.springframework.data.redis.connection.stream.StreamRecords;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * Redis 결과 스트림을 소비자 그룹으로 읽어 {@link JobResultPublisher}로 알린 뒤 지운다. 알리지 못한 결과는 확인하지 않은
 * 채 남겨 두었다가 다시 읽는다. 결과를 받으면 그 대상의 열린 작업 표시를 지운다.
 * 남은 결과는 읽은 서버가 누구였든 그룹 전체에서 가져온다. 배포로 서버 이름이 바뀌거나 서버가 죽어도 다른 서버가 이어받는다.
 * 정한 횟수만큼 읽고도 기록하지 못한 결과는 작업 실패로 알리고 버린 결과 스트림(결과 스트림 이름 + ':dead')으로 옮긴다.
 */
@Component
class RedisJobResultReader {

    static final String RESULT_FIELD = "result";

    private static final Logger log = LoggerFactory.getLogger(RedisJobResultReader.class);
    private static final int BATCH = 20;
    private static final int DEAD_KEPT = 1000;
    private static final Duration CONSUMER_KEPT = Duration.ofDays(1);
    private static final String GIVE_UP_ERROR = "The result could not be recorded.";

    private final StringRedisTemplate redis;
    private final JsonMapper json;
    private final JobResultPublisher publisher;
    private final String resultStream;
    private final String openJobs;
    private final String group;
    private final String consumer;
    private final Duration retryInterval;
    private final int maxDeliveries;
    private volatile boolean groupReady;

    RedisJobResultReader(StringRedisTemplate redis, JsonMapper json, JobResultPublisher publisher,
            @Value("${hiremate.jobs.stream}") String stream,
            @Value("${hiremate.jobs.result-stream}") String resultStream,
            @Value("${hiremate.jobs.group}") String group, @Value("${hiremate.jobs.consumer}") String consumer,
            @Value("${hiremate.jobs.retry-interval}") Duration retryInterval,
            @Value("${hiremate.jobs.max-deliveries}") int maxDeliveries) {
        this.redis = redis;
        this.json = json;
        this.publisher = publisher;
        this.resultStream = resultStream;
        this.openJobs = RedisJobStreams.openJobs(stream);
        this.group = group;
        this.consumer = consumer;
        this.retryInterval = retryInterval;
        this.maxDeliveries = maxDeliveries;
    }

    @Scheduled(fixedDelayString = "${hiremate.jobs.poll-interval}")
    void readNew() {
        try {
            ensureGroup();
            List<MapRecord<String, Object, Object>> records = redis.opsForStream().read(
                    Consumer.from(group, consumer), StreamReadOptions.empty().count(BATCH),
                    StreamOffset.create(resultStream, ReadOffset.lastConsumed()));
            if (records != null) {
                records.forEach(this::handle);
            }
        } catch (RuntimeException exception) {
            failed(exception);
        }
    }

    /**
     * 읽고 기록하지 못한 채 재시도 간격이 지난 결과를 이 서버가 가져와 다시 기록한다. 다른 서버가 읽던 결과도 가져온다.
     * 재시도 간격 안에 읽은 결과는 그 서버가 처리 중일 수 있어 건드리지 않는다.
     */
    @Scheduled(fixedDelayString = "${hiremate.jobs.retry-interval}")
    void readPending() {
        try {
            ensureGroup();
            for (PendingMessage pending : redis.opsForStream().pending(resultStream, group, Range.unbounded(),
                    BATCH)) {
                if (pending.getElapsedTimeSinceLastDelivery().compareTo(retryInterval) < 0) {
                    continue;
                }
                boolean giveUp = pending.getTotalDeliveryCount() >= maxDeliveries;
                for (MapRecord<String, Object, Object> record : redis.opsForStream().claim(resultStream, group,
                        consumer, retryInterval, pending.getId())) {
                    if (giveUp) {
                        giveUp(record);
                    } else {
                        handle(record);
                    }
                }
            }
            forgetIdleConsumers();
        } catch (RuntimeException exception) {
            failed(exception);
        }
    }

    private void failed(RuntimeException exception) {
        // Redis를 비웠으면 그룹부터 다시 만든다
        groupReady = false;
        log.warn("Job results could not be read: {}", exception.getMessage());
    }

    /** 배포마다 서버 이름이 바뀌어도 그룹에 예전 이름이 쌓이지 않게, 남은 결과 없이 오래 쉰 이름을 지운다. */
    private void forgetIdleConsumers() {
        redis.opsForStream().consumers(resultStream, group).stream()
                .filter(other -> !other.consumerName().equals(consumer) && other.pendingCount() == 0
                        && other.idleTime().compareTo(CONSUMER_KEPT) > 0)
                .forEach(other -> redis.opsForStream().deleteConsumer(resultStream,
                        Consumer.from(group, other.consumerName())));
    }

    private void ensureGroup() {
        if (groupReady) {
            return;
        }
        try {
            redis.opsForStream().createGroup(resultStream, ReadOffset.from("0"), group);
        } catch (DataAccessException exception) {
            if (!String.valueOf(exception.getMostSpecificCause().getMessage()).contains("BUSYGROUP")) {
                throw exception;
            }
        }
        groupReady = true;
    }

    private void handle(MapRecord<String, Object, Object> record) {
        JobResult result = parse(record);
        if (result == null) {
            return;
        }
        if (result.status() == JobStatus.FAILED) {
            log.warn("Job {} {} for {} failed: {}", result.type(), result.jobId(), result.target(), result.error());
        }
        try {
            publisher.publish(result);
        } catch (RuntimeException exception) {
            log.warn("Job result {} was not recorded and will be read again", result.jobId(), exception);
            return;
        }
        remove(record);
        close(result);
    }

    /**
     * 여러 번 읽고도 기록하지 못한 결과를 그만 읽는다. 받는 모듈이 분석 실패로 남겨 담당자가 다시 요청할 수 있게 작업 실패로
     * 한 번 알리고, 그것도 기록하지 못하면 열린 작업만 닫아 넣은 모듈이 작업을 다시 넣을 수 있게 한다.
     */
    private void giveUp(MapRecord<String, Object, Object> record) {
        JobResult result = parse(record);
        if (result == null) {
            return;
        }
        log.error("Job result {} {} for {} was not recorded after {} reads and was moved to {}", result.type(),
                result.jobId(), result.target(), maxDeliveries, deadStream());
        try {
            publisher.publish(new JobResult(result.jobId(), result.type(), result.target(), JobStatus.FAILED, null,
                    GIVE_UP_ERROR));
        } catch (RuntimeException exception) {
            log.error("Job {} could not be recorded as failed either", result.jobId(), exception);
        }
        redis.opsForStream().add(StreamRecords
                .string(Map.of(RESULT_FIELD, String.valueOf(record.getValue().get(RESULT_FIELD))))
                .withStreamKey(deadStream()));
        redis.opsForStream().trim(deadStream(), DEAD_KEPT);
        remove(record);
        close(result);
    }

    private JobResult parse(MapRecord<String, Object, Object> record) {
        try {
            return json.readValue(String.valueOf(record.getValue().get(RESULT_FIELD)), JobResult.class);
        } catch (RuntimeException exception) {
            log.error("Unreadable job result {} was dropped", record.getId(), exception);
            remove(record);
            return null;
        }
    }

    private void close(JobResult result) {
        String field = RedisJobStreams.openKey(result.type(), result.target());
        if (result.jobId().toString().equals(redis.opsForHash().get(openJobs, field))) {
            redis.opsForHash().delete(openJobs, field);
        }
    }

    private String deadStream() {
        return resultStream + ":dead";
    }

    private void remove(MapRecord<String, Object, Object> record) {
        redis.opsForStream().acknowledge(group, record);
        redis.opsForStream().delete(record);
    }
}
