package com.hiremate.screening;

import com.hiremate.apply.ApplicantDocument;
import com.hiremate.apply.NormalizedDocumentView;
import com.hiremate.posting.DocumentType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.List;

/**
 * 지원자 카드 (STG-06). 문서 Viewer와 메모를 함께 준다.
 * schoolMentions는 블라인드 채용 서류 전형에서 서류에 출신 학교를 쓴 문장이다. 학교 이름은 가린 채로 주고, 감점이나 불합격은
 * HR이 정한다. schoolCleared면 HR이 확인해 블라인드 위반 의심을 해제했다 (해제 취소할 수 있다).
 * originalsWithName은 원본 PDF에 지원자 이름이 그대로 있는 서류다. 화면은 이름을 가리므로 원본을 열면 이름이 보인다고 알린다.
 * normalized는 정제를 마친 서류의 정제 문서(서류 원문)다. 화면이 근거 보기 · 원문 보기에서 표 · 목록으로 그린다.
 * pageDocuments는 지원자가 쪽 문서로 낸 서류(포트폴리오, 경험기술서)다. 화면은 이 서류의 정리보다 문서를 먼저 보인다.
 */
public record CandidateDetail(CandidateRow row, String email, String phone, Instant submittedAt,
        @Schema(nullable = true) String certificates, List<ApplicantDocument> documents, String memo,
        List<String> schoolMentions, boolean schoolCleared, List<DocumentType> originalsWithName,
        List<NormalizedDocumentView> normalized, List<DocumentType> pageDocuments) {

    /** 면접관에게 보낼 카드: 이번 전형의 결정을 뺀다. 메모는 그대로 보인다. */
    public CandidateDetail hideDecision() {
        return new CandidateDetail(row.hideDecision(), email, phone, submittedAt, certificates, documents, memo,
                schoolMentions, schoolCleared, originalsWithName, normalized, pageDocuments);
    }
}
