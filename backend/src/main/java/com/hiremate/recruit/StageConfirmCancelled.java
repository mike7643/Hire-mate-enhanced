package com.hiremate.recruit;

import java.util.UUID;

/**
 * 담당자가 전형 결과 확정을 취소하려 한다. 확정 취소 트랜잭션 안에서, 전형을 진행 중으로 돌리기 전에 알린다.
 * 확정을 보고 만든 것(안내 초안, 다음 면접 일정)은 받는 모듈이 지우고, 이미 되돌릴 수 없으면(안내를 보냈으면)
 * 예외를 던져 취소를 막는다.
 */
public record StageConfirmCancelled(UUID stageId, UUID companyId) {
}
