package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.util.UUID;

/**
 * 제출 문서와 본문. 본문은 문서 Viewer와 분석 근거에 쓴다. 정제를 마친 서류는 정제 문서를 펼친 글이고(NormalizedDocument.readingText),
 * 정제 전이거나 정제에 실패한 서류는 PDF에서 추출한 글이다. AI Agent(서류 분석, 면접 질문, Chat)는 모두 이 본문을 읽는다.
 * 공통 칸 지원서의 서류는 지원서 칸을 그린 정제 문서의 글이고, 원본 PDF를 올리지 않았으면 fileId가 null이다.
 */
public record ApplicantDocument(DocumentType type, @Schema(nullable = true) UUID fileId, String fileName, long size,
        String text) {
}
