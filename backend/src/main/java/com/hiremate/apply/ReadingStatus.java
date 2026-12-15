package com.hiremate.apply;

import java.time.Instant;
import java.util.List;

/**
 * 지원자 화면이 보는 파일 읽기 상태. 물어볼 점은 확인 대화가 꺼내 묻으므로 주지 않는다. 쪽별 파일 글도 주지 않는다.
 *
 * @param documents 올린 파일마다 쪽 수와 읽었는지. 읽는 중이면 다 읽은 파일만, 실패면 빈 목록
 * @param slots DONE이면 채운 칸. 읽는 중이면 다 읽은 파일에서 채운 칸(아직 없으면 null), 실패면 null
 * @param submitUntil 마감 뒤 늦은 제출을 받는 동안이면 그 끝, 아니면 null
 */
public record ReadingStatus(Status status, List<IntakeReading.ReadDocument> documents, IntakeSlots slots,
        Instant submitUntil) {

    public enum Status {
        READING, DONE, FAILED
    }
}
