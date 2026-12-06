package com.hiremate.posting;

import java.util.Set;
import java.util.UUID;

/**
 * 지원서를 받을 공고. 공고에서 필수로 정한 추가 서류도 지원서의 필수 항목이 된다 (FR-07).
 * blind는 블라인드 채용이다. 켜져 있으면 서류 본문의 학교 이름과 학점을 가려 저장한다 (BlindMask).
 * form은 지원서 구성이다. null이면 지금까지의 PDF 지원서(이력서 · 자기소개서 필수)를 받는다.
 */
public record ApplicationTarget(UUID postingId, UUID recruitmentId, UUID companyId, String companyName,
        String postingTitle, Set<DocumentType> requiredExtras, boolean blind, ApplicationFormSpec form) {
}
