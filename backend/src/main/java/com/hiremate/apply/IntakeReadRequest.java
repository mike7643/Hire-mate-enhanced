package com.hiremate.apply;

import com.hiremate.file.PdfText;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.DocumentType;
import java.util.List;
import java.util.UUID;

/**
 * 제출 전 파일 읽기 작업(intake/read)의 요청 본문. 파일은 저장하지 않는다. Java PDF 파서가 추출한 쪽과 PDF 원본을 함께 넘긴다.
 *
 * @param form 공고의 지원서 구성. 꺼진 칸은 채우지 않는다
 */
public record IntakeReadRequest(UUID readingId, UUID companyId, UUID recruitmentId, boolean blind,
        ApplicationFormSpec form, List<File> documents) {

    public IntakeReadRequest {
        documents = List.copyOf(documents);
    }

    /**
     * type은 RESUME, PORTFOLIO, EXPERIENCE 가운데 하나다.
     *
     * @param content PDF 원본. ai 워커가 쪽 이미지를 만들어 읽을 때 쓴다. JSON에서는 base64다
     */
    public record File(DocumentType type, List<PdfText.Page> pages, byte[] content) {

        public File {
            pages = List.copyOf(pages);
            content = content == null ? null : content.clone();
        }
    }
}
