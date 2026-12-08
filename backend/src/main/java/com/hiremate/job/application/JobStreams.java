package com.hiremate.job.application;

import com.hiremate.job.Job;
import java.util.Optional;

/** 작업을 넣는 Redis 스트림. 결과를 받기 전까지는 대상(type, target)마다 열린 작업으로 남겨 둔다. */
public interface JobStreams {

    void add(Job job);

    boolean isOpen(String type, String target);

    /** 워커가 끝나기 전에 알린 중간 결과 JSON. 없으면 빈 값이다. 중간 결과를 알리지 않는 스트림은 늘 빈 값이다. */
    default Optional<String> progress(String type, String target) {
        return Optional.empty();
    }
}
