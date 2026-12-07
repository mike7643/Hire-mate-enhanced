package com.hiremate.posting;

import java.time.Instant;
import java.util.UUID;

/**
 * 접수 기간이 끝난 공고의 자동 마감을 미룰 이유. 다른 모듈이 구현하면 마감 스케줄러가 미룬다.
 * 마감 전에 시작한 지원서 작업이 마감 뒤에 끝나 제출을 늦게 받을 때, 첫 전형이 그 지원서 없이 시작하지 않게 한다.
 * 담당자가 직접 마감하면 미루지 않는다.
 */
public interface PostingCloseHold {

    boolean holds(UUID postingId, Instant closeAt, Instant now);
}
