package com.hiremate.job.infra;

import com.hiremate.job.Job;
import com.hiremate.job.application.JobStreams;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.connection.stream.StreamRecords;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * Redis 작업 스트림. 작업은 'job' 필드에 JSON(contract/Job.json)으로 넣는다. 결과를 받을 때까지 대상마다
 * 열린 작업 표(스트림 이름 + ':open' 해시)에 작업 ID를 남긴다.
 * 지원자가 화면에서 기다리는 작업(intake/…)은 담당자 작업 뒤에 줄 서지 않게 지원자 전용 스트림(스트림 이름 + ':intake')에 넣는다.
 * 열린 작업 표는 같은 표를 쓴다. 워커가 끝나기 전에 알리는 중간 결과는 그 작업 스트림 이름 + ':progress:{type}:{target}' 키에
 * 둔다(ai worker/runner.py의 progress_key와 같다).
 */
@Component
class RedisJobStreams implements JobStreams {

    static final String JOB_FIELD = "job";
    static final String INTAKE_PREFIX = "intake/";
    static final String INTAKE_SUFFIX = ":intake";

    private final StringRedisTemplate redis;
    private final JsonMapper json;
    private final String stream;

    RedisJobStreams(StringRedisTemplate redis, JsonMapper json, @Value("${hiremate.jobs.stream}") String stream) {
        this.redis = redis;
        this.json = json;
        this.stream = stream;
    }

    @Override
    public void add(Job job) {
        redis.opsForStream().add(StreamRecords.string(Map.of(JOB_FIELD, json.writeValueAsString(job)))
                .withStreamKey(streamOf(job.type())));
        redis.opsForHash().put(openJobs(stream), openKey(job.type(), job.target()), job.jobId().toString());
    }

    @Override
    public boolean isOpen(String type, String target) {
        return redis.opsForHash().hasKey(openJobs(stream), openKey(type, target));
    }

    @Override
    public Optional<String> progress(String type, String target) {
        return Optional.ofNullable(redis.opsForValue().get(progressKey(streamOf(type), type, target)));
    }

    static String progressKey(String stream, String type, String target) {
        return stream + ":progress:" + openKey(type, target);
    }

    String streamOf(String type) {
        return type.startsWith(INTAKE_PREFIX) ? stream + INTAKE_SUFFIX : stream;
    }

    static String openJobs(String stream) {
        return stream + ":open";
    }

    static String openKey(String type, String target) {
        return type + ":" + target;
    }
}
