package com.hiremate.apply.application;

import com.hiremate.apply.domain.ApplicationReadingRepository;
import com.hiremate.posting.PostingCloseHold;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Component;

/**
 * 마감 전에 시작한 파일 읽기가 아직 끝나지 않았거나 늦은 제출을 받는 동안이면 공고의 자동 마감을 미룬다.
 * 첫 전형이 늦게 제출한 지원서 없이 시작하지 않게 한다.
 */
@Component
class ReadingCloseHold implements PostingCloseHold {

    private final ApplicationReadingRepository readings;

    ReadingCloseHold(ApplicationReadingRepository readings) {
        this.readings = readings;
    }

    @Override
    public boolean holds(UUID postingId, Instant closeAt, Instant now) {
        return readings.findByPostingId(postingId).stream().anyMatch(reading -> reading.holdsClose(closeAt, now));
    }
}
