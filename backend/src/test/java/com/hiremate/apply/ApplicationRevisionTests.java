package com.hiremate.apply;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static com.hiremate.TestFixtures.applicationForm;
import static com.hiremate.TestFixtures.pdf;
import static com.hiremate.TestFixtures.publishWithForm;
import static com.hiremate.TestFixtures.question;
import static com.hiremate.TestFixtures.structuredForm;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures.Posting;
import com.hiremate.apply.domain.JobApplicationRepository;
import com.hiremate.posting.DocumentType;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import tools.jackson.databind.JsonNode;

class ApplicationRevisionTests extends IntegrationTest {

    private static final String PASSWORD = "test-password-1";

    @Autowired
    private ApplicationService applications;

    @Autowired
    private JobApplicationRepository applicationRows;

    @Test
    @DisplayName("이메일과 비밀번호로 지원서를 다시 열고, 마감 전이면 고친 칸으로 서류를 다시 그리고 다시 분석한다")
    void signsInAndRevisesBeforeClose() throws Exception {
        TestApi hr = newHr();
        Posting posting = posting(hr);
        submit(posting, "mine@example.com");
        UUID applicationId = onlyApplication(hr, posting);
        awaitAnalysis(applicationId);
        UUID resumeId = documentId(applicationId, DocumentType.RESUME);
        TestApi applicant = anonymous();

        expect(applicant.get(minePath(posting)), 401);
        JsonNode opened = json(expect(applicant.post(lookupPath(posting),
                Map.of("email", " Mine@Example.com ", "password", PASSWORD)), 200));
        assertThat(opened.path("applicationNo").asInt()).isEqualTo(1);
        assertThat(opened.path("name").asString()).isEqualTo("정유민");
        assertThat(opened.path("editable").asBoolean()).isTrue();
        assertThat(opened.path("lock").isNull()).isTrue();
        assertThat(opened.path("content").path("careers").get(0).path("company").asString()).isEqualTo("한빛정보시스템");
        assertThat(opened.has("analysisStatus")).isFalse();
        assertThat(json(expect(applicant.get(minePath(posting)), 200)).path("applicationNo").asInt()).isEqualTo(1);

        Map<String, Object> changed = new HashMap<>(content());
        changed.put("careers", List.of(Map.of("company", "새빛소프트", "role", "백엔드 개발", "start", "2023.03",
                "lines", List.of("정산 서버 개발"))));
        Map<String, Object> revision = revision(changed);
        revision.put("resume", new TestApi.FilePart("새 이력서.pdf", "application/pdf", pdf("New resume")));
        JsonNode revised = json(expect(applicant.multipart(minePath(posting), revision), 200));

        assertThat(revised.path("revisedAt").isNull()).isFalse();
        assertThat(revised.path("files")).hasSize(1);
        assertThat(revised.path("files").get(0).path("fileName").asString()).isEqualTo("새 이력서.pdf");
        ApplicantDetail detail = applications.detail(hr.companyId(), applicationId);
        assertThat(detail.documents().getFirst().text()).contains("새빛소프트").doesNotContain("한빛정보시스템");
        assertThat(documentId(applicationId, DocumentType.RESUME)).isEqualTo(resumeId);
        assertThat(awaitAnalysis(applicationId)).isEqualTo(AnalysisStatus.DONE);
    }

    @Test
    @DisplayName("틀린 비밀번호와 없는 이메일은 같은 401이고, 5번 연달아 틀리면 맞는 비밀번호도 잠시 받지 않는다")
    void rejectsWrongPasswordWithoutRevealingEmail() throws Exception {
        TestApi hr = newHr();
        Posting posting = posting(hr);
        submit(posting, "wrong@example.com");
        TestApi applicant = anonymous();

        JsonNode wrong = json(expect(applicant.post(lookupPath(posting),
                Map.of("email", "wrong@example.com", "password", "not-the-password")), 401));
        JsonNode unknown = json(expect(applicant.post(lookupPath(posting),
                Map.of("email", "nobody@example.com", "password", PASSWORD)), 401));
        assertThat(unknown).isEqualTo(wrong);
        expect(applicant.get(minePath(posting)), 401);

        for (int attempt = 1; attempt < 5; attempt++) {
            expect(applicant.post(lookupPath(posting),
                    Map.of("email", "wrong@example.com", "password", "not-the-password")), 401);
        }
        JsonNode locked = json(expect(applicant.post(lookupPath(posting),
                Map.of("email", "wrong@example.com", "password", PASSWORD)), 401));
        assertThat(locked).isEqualTo(wrong);
        assertThat(applicationRows.findById(onlyApplication(hr, posting)).orElseThrow().getLookupLockedUntil())
                .isAfter(Instant.now());
    }

    @Test
    @DisplayName("마감한 공고의 지원서는 다시 볼 수 있지만 고칠 수 없다")
    void refusesRevisionAfterClose() throws Exception {
        TestApi hr = newHr();
        Posting posting = posting(hr);
        submit(posting, "closed@example.com");
        TestApi applicant = anonymous();
        expect(applicant.post(lookupPath(posting), Map.of("email", "closed@example.com", "password", PASSWORD)), 200);

        expect(hr.post("/api/recruitments/" + posting.recruitmentId() + "/posting/close", null), 200);

        JsonNode mine = json(expect(applicant.get(minePath(posting)), 200));
        assertThat(mine.path("editable").asBoolean()).isFalse();
        assertThat(mine.path("lock").asString()).isEqualTo("CLOSED");
        Map<String, Object> changed = new HashMap<>(content());
        changed.put("projects", List.of());
        expect(applicant.multipart(minePath(posting), revision(changed)), 409);
        assertThat(applications.detail(hr.companyId(), onlyApplication(hr, posting)).documents().get(2).text())
                .contains("결제 API 개편");
    }

    @Test
    @DisplayName("다시 연 지원서는 그 공고에서만 쓰고, 다른 공고의 지원서는 열지 못한다")
    void keepsSignInWithinPosting() throws Exception {
        TestApi hr = newHr();
        Posting first = posting(hr);
        Posting second = posting(newHr());
        submit(first, "scope@example.com");
        TestApi applicant = anonymous();

        expect(applicant.post(lookupPath(second), Map.of("email", "scope@example.com", "password", PASSWORD)), 401);
        expect(applicant.post(lookupPath(first), Map.of("email", "scope@example.com", "password", PASSWORD)), 200);
        expect(applicant.get(minePath(second)), 401);
        expect(applicant.multipart(minePath(second), revision(content())), 401);

        expect(applicant.post(minePath(first) + "/sign-out", null), 204);
        expect(applicant.get(minePath(first)), 401);
    }

    private static Posting posting(TestApi hr) throws Exception {
        return publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
    }

    private void submit(Posting posting, String email) throws Exception {
        expect(anonymous().multipart(posting.applyPath(), structuredForm(email, content())), 201);
    }

    private static String lookupPath(Posting posting) {
        return "/api/public/postings/" + posting.postingId() + "/applications/lookup";
    }

    private static String minePath(Posting posting) {
        return "/api/public/postings/" + posting.postingId() + "/applications/mine";
    }

    private static Map<String, Object> revision(Map<String, Object> content) throws Exception {
        return new HashMap<>(Map.of("content", structuredForm("", content).get("content")));
    }

    private UUID documentId(UUID applicationId, DocumentType type) {
        return applicationRows.findById(applicationId).map(application -> applications
                .normalizedDocuments(application.getCompanyId(), applicationId).stream()
                .filter(view -> view.type() == type)
                .findFirst().orElseThrow().document().document().id()).orElseThrow();
    }

    private AnalysisStatus awaitAnalysis(UUID applicationId) throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(15));
        while (Instant.now().isBefore(deadline)) {
            AnalysisStatus status = applicationRows.findById(applicationId).orElseThrow().getAnalysisStatus();
            if (status != AnalysisStatus.PENDING) {
                return status;
            }
            Thread.sleep(200);
        }
        throw new AssertionError("Analysis did not finish.");
    }

    private static UUID onlyApplication(TestApi hr, Posting posting) throws Exception {
        return UUID.fromString(json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"),
                200)).path("items").get(0).path("applicationId").asString());
    }

    private static Map<String, Object> content() {
        return Map.of(
                "careers", List.of(Map.of("company", "한빛정보시스템", "role", "백엔드 개발", "start", "2021.03",
                        "end", "2023.02", "lines", List.of("주문 · 결제 서버 개발과 운영"))),
                "projects", List.of(Map.of("name", "결제 API 개편", "where", "한빛정보시스템", "start", "2022.09",
                        "end", "2023.06", "team", "", "lines", List.of("결제 승인 흐름을 Kafka 기반 비동기 구조로 개편"),
                        "skills", List.of("Java", "Kafka"))),
                "education", List.of(),
                "certificates", List.of(Map.of("name", "정보처리기사", "date", "2020.11")),
                "answers", List.of(Map.of("questionId", "q1", "text", "결제 도메인에서 일하고 싶습니다.")));
    }
}
