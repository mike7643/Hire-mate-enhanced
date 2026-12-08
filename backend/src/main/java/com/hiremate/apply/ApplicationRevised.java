package com.hiremate.apply;

import java.util.UUID;

/**
 * 지원자가 마감 전에 공통 칸 지원서를 고쳤다. 접수({@link ApplicationSubmitted})처럼 서류 색인과 분석을 다시 맡기고, 접수 확인 메일은
 * 다시 보내지 않는다.
 */
public record ApplicationRevised(UUID applicationId, UUID recruitmentId, UUID companyId) {
}
