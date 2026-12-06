package com.hiremate.apply;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestFixtures.applicationForm;
import static com.hiremate.TestFixtures.form;
import static com.hiremate.TestFixtures.publish;
import static com.hiremate.TestFixtures.publishBlind;
import static com.hiremate.TestFixtures.publishWithForm;
import static com.hiremate.TestFixtures.question;
import static com.hiremate.TestFixtures.structuredForm;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures.Posting;
import com.hiremate.posting.DocumentType;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.event.ApplicationEvents;
import org.springframework.test.context.event.RecordApplicationEvents;

@RecordApplicationEvents
class DocumentNormalizationIntegrationTests extends IntegrationTest {
    @Autowired
    private DocumentNormalizationService normalization;

    @Autowired
    private ApplicationEvents events;

    @Autowired
    private JdbcTemplate jdbc;

    @Autowired
    private ApplicationService applications;

    @Test
    void submittedPdfCanBeQueuedAndNormalizedJsonIsPersisted() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        String email = "normalize-" + UUID.randomUUID() + "@example.com";
        expect(anonymous().multipart(posting.applyPath(), form(email, false)), 201);
        UUID applicationId = jdbc.queryForObject("select id from applications where email = ?", UUID.class, email);
        UUID recruitmentId = UUID.fromString(posting.recruitmentId());
        normalization.submit(hr.companyId(), recruitmentId, applicationId);
        UUID documentId = jdbc.queryForObject("select id from application_documents where application_id = ?"
                + " and type = 'RESUME'", UUID.class, applicationId);
        UUID jobId = jdbc.queryForObject("select normalization_job_id from application_documents where id = ?",
                UUID.class, documentId);
        assertThat(jobId).isNotNull();
        var result = new NormalizedDocument("1.0", new NormalizedDocument.Metadata(documentId, "resume", null, 1),
                List.of(new NormalizedDocument.Paragraph("block-0001", List.of(1), "정제 결과")));
        normalization.complete(documentId, jobId, result);
        String saved = jdbc.queryForObject("select normalized_document::text from application_documents where id = ?",
                String.class, documentId);
        assertThat(saved).contains("정제 결과", "block-0001");
    }

    @Test
    @DisplayName("지원자 카드와 AI가 읽는 본문은 정제를 마친 서류의 정제 문서를 쓰고, 블라인드 채용이면 이름을 가린다 (저장본은 그대로)")
    void completedNormalizationIsShownWithTheApplicantNameMasked() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishBlind(hr);
        String email = "normalize-blind-" + UUID.randomUUID() + "@example.com";
        expect(anonymous().multipart(posting.applyPath(), form(email, false)), 201);
        UUID applicationId = jdbc.queryForObject("select id from applications where email = ?", UUID.class, email);
        normalization.submit(hr.companyId(), UUID.fromString(posting.recruitmentId()), applicationId);
        UUID documentId = jdbc.queryForObject("select id from application_documents where application_id = ?"
                + " and type = 'RESUME'", UUID.class, applicationId);
        UUID jobId = jdbc.queryForObject("select normalization_job_id from application_documents where id = ?",
                UUID.class, documentId);
        assertThat(applications.normalizedDocuments(hr.companyId(), applicationId)).isEmpty();

        normalization.complete(documentId, jobId, new NormalizedDocument("1.0",
                new NormalizedDocument.Metadata(documentId, "resume", null, 1),
                List.of(new NormalizedDocument.Paragraph("block-0001", List.of(1), "정유민입니다. 결제 API를 만들었다"))));

        List<NormalizedDocumentView> shown = applications.normalizedDocuments(hr.companyId(), applicationId);
        assertThat(shown).extracting(NormalizedDocumentView::type).containsExactly(DocumentType.RESUME);
        var paragraph = (NormalizedDocument.Paragraph) shown.getFirst().document().blocks().getFirst();
        assertThat(paragraph.text()).doesNotContain("정유민").contains("결제 API를 만들었다");
        // 서류 분석 · 면접 질문 · Chat이 받는 본문도 PDF 글 대신 정제 문서를 펼친 글이다
        ApplicantDocument resume = applications.detailForAnalysis(applicationId).documents().stream()
                .filter(document -> document.type() == DocumentType.RESUME).findFirst().orElseThrow();
        assertThat(resume.text()).doesNotContain("정유민").contains("결제 API를 만들었다");
        assertThat(jdbc.queryForObject("select normalized_document::text from application_documents where id = ?",
                String.class, documentId)).contains("정유민");
    }

    @Test
    @DisplayName("파일도 회사 문항도 없는 공통 칸 지원서는 기다릴 정제가 없어 바로 서류 분석을 알린다")
    void structuredApplicationStartsAnalysisWithoutFiles() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("NONE"), false);
        String email = "structured-" + UUID.randomUUID() + "@example.com";
        expect(anonymous().multipart(posting.applyPath(), structuredForm(email, Map.of("careers",
                List.of(Map.of("company", "한빛정보시스템", "role", "백엔드 개발", "start", "2021.03",
                        "lines", List.of("결제 서버 개발"))),
                "projects", List.of(), "education", List.of(), "certificates", List.of(), "answers", List.of()))),
                201);
        UUID applicationId = jdbc.queryForObject("select id from applications where email = ?", UUID.class, email);

        normalization.submit(hr.companyId(), UUID.fromString(posting.recruitmentId()), applicationId);

        assertThat(events.stream(ApplicationDocumentsNormalized.class))
                .extracting(ApplicationDocumentsNormalized::applicationId).containsExactly(applicationId);
    }

    @Test
    @DisplayName("공통 칸 지원서의 서류는 정제를 마친 상태라 접수 처리에서 바로 색인을 맡긴다")
    void structuredDocumentsAreIndexed() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        String email = "structured-index-" + UUID.randomUUID() + "@example.com";
        expect(anonymous().multipart(posting.applyPath(), structuredForm(email, Map.of("careers",
                List.of(Map.of("company", "한빛정보시스템", "role", "백엔드 개발", "start", "2021.03",
                        "lines", List.of("결제 서버 개발"))),
                "projects", List.of(), "education", List.of(), "certificates", List.of(),
                "answers", List.of(Map.of("questionId", "q1", "text", "결제를 더 잘 만들고 싶습니다."))))), 201);
        UUID applicationId = jdbc.queryForObject("select id from applications where email = ?", UUID.class, email);
        List<UUID> documentIds = jdbc.queryForList("select id from application_documents where application_id = ?",
                UUID.class, applicationId);

        normalization.submit(hr.companyId(), UUID.fromString(posting.recruitmentId()), applicationId);

        assertThat(documentIds).hasSize(2);
        assertThat(events.stream(DocumentNormalized.class)).extracting(DocumentNormalized::documentId)
                .containsExactlyInAnyOrderElementsOf(documentIds);
    }
}
