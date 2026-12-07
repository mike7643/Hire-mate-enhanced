package com.hiremate.apply;

import com.hiremate.file.PdfText;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.DocumentType;
import java.util.List;
import java.util.UUID;

/**
 * 제출 전 파일 읽기 작업(intake/read)의 요청 본문. 파일은 저장하지 않고 Java PDF 파서가 추출한 쪽만 넘긴다.
 *
 * @param form 공고의 지원서 구성. 꺼진 칸은 채우지 않는다
 */
public record IntakeReadRequest(UUID readingId, UUID companyId, UUID recruitmentId, boolean blind,
        ApplicationFormSpec form, List<File> documents) {

    public IntakeReadRequest {
        documents = List.copyOf(documents);
    }

    /** type은 RESUME · PORTFOLIO다. */
    public record File(DocumentType type, List<PdfText.Page> pages) {

        public File {
            pages = List.copyOf(pages);
        }
    }
}
