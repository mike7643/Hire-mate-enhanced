package com.hiremate.apply;

import java.util.UUID;

/**
 * 시작한 파일 읽기.
 *
 * @param request 읽기 작업 요청. 올린 파일에 읽을 글이 없어 바로 실패로 둔 읽기는 null이다
 */
public record OpenedReading(UUID readingId, IntakeReadRequest request) {
}
