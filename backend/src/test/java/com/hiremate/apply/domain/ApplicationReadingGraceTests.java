package com.hiremate.apply.domain;

import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.apply.ReadingStatus;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ApplicationReadingGraceTests {

    private static final Instant CLOSE = Instant.parse("2026-12-07T09:00:00Z");

    @Test
    @DisplayName("마감 전에 시작해 마감 뒤에 끝난 읽기만 끝난 때부터 2시간 늦은 제출을 받는다")
    void submitUntilOnlyWhenReadingCrossesClose() {
        ApplicationReading crossing = finished(CLOSE.minusSeconds(600), CLOSE.plusSeconds(300));
        assertThat(crossing.submitUntil(CLOSE, null)).contains(CLOSE.plusSeconds(300).plus(Duration.ofHours(2)));
        assertThat(crossing.submitUntil(CLOSE, CLOSE.plusSeconds(400))).isEmpty();
        assertThat(finished(CLOSE.minusSeconds(600), CLOSE.minusSeconds(60)).submitUntil(CLOSE, null)).isEmpty();
        assertThat(finished(CLOSE.plusSeconds(10), CLOSE.plusSeconds(60)).submitUntil(CLOSE, null)).isEmpty();
        assertThat(reading(CLOSE.minusSeconds(600)).submitUntil(CLOSE, null)).isEmpty();
    }

    @Test
    @DisplayName("마감 전에 시작한 읽기가 아직 읽는 중이거나 늦은 제출을 받는 동안 자동 마감을 미룬다")
    void holdsCloseWhileReadingOrInGrace() {
        Instant started = CLOSE.minusSeconds(600);
        assertThat(reading(started).holdsClose(CLOSE, CLOSE.plusSeconds(60))).isTrue();
        assertThat(reading(started).holdsClose(CLOSE, started.plus(ApplicationReading.READ_LIMIT))).isFalse();
        ApplicationReading crossing = finished(started, CLOSE.plusSeconds(300));
        assertThat(crossing.holdsClose(CLOSE, CLOSE.plusSeconds(300).plus(Duration.ofHours(2)))).isTrue();
        assertThat(crossing.holdsClose(CLOSE, CLOSE.plusSeconds(301).plus(Duration.ofHours(2)))).isFalse();
        assertThat(finished(started, CLOSE.minusSeconds(1)).holdsClose(CLOSE, CLOSE.plusSeconds(60))).isFalse();
        assertThat(reading(CLOSE.plusSeconds(1)).holdsClose(CLOSE, CLOSE.plusSeconds(60))).isFalse();
    }

    @Test
    @DisplayName("제한 시간 안에 끝나지 않은 읽기는 실패로 보이고, 작업 ID를 기록하기 전에 온 결과도 받는다")
    void staleReadingFailsAndEarlyResultIsAccepted() {
        ApplicationReading reading = reading(CLOSE);
        assertThat(reading.statusAt(CLOSE.plus(ApplicationReading.READ_LIMIT))).isEqualTo(ReadingStatus.Status.FAILED);
        UUID jobId = UUID.randomUUID();
        assertThat(reading.awaits(jobId)).isTrue();
        reading.queue(jobId);
        assertThat(reading.awaits(UUID.randomUUID())).isFalse();
        assertThat(reading.awaits(jobId)).isTrue();
        reading.complete("{}", CLOSE);
        assertThat(reading.awaits(jobId)).isFalse();
    }

    private static ApplicationReading reading(Instant started) {
        return new ApplicationReading(UUID.randomUUID(), "resume", 1, null, 0, null, 0, started);
    }

    private static ApplicationReading finished(Instant started, Instant finished) {
        ApplicationReading reading = reading(started);
        reading.complete("{}", finished);
        return reading;
    }
}
