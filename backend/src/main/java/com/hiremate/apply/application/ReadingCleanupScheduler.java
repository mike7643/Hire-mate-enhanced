package com.hiremate.apply.application;

import com.hiremate.apply.ApplicationReadingService;
import java.time.Instant;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** 시작한 지 6시간이 지난 제출 전 파일 읽기 기록을 10분마다 지운다. */
@Component
class ReadingCleanupScheduler {

    private final ApplicationReadingService readings;

    ReadingCleanupScheduler(ApplicationReadingService readings) {
        this.readings = readings;
    }

    @Scheduled(fixedDelayString = "${hiremate.apply.reading-cleanup-ms:600000}")
    void cleanup() {
        readings.cleanup(Instant.now());
    }
}
