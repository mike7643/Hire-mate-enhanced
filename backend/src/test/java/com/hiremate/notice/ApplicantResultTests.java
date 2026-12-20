package com.hiremate.notice;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures;
import com.hiremate.apply.AnalysisStatus;
import com.hiremate.apply.ApplicantInfo;
import com.hiremate.apply.ApplicationService;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import tools.jackson.databind.JsonNode;

/** 지원자가 다시 연 지원서에서 전형 결과를 본다. 담당자가 안내를 보낸 결과만 보인다. */
class ApplicantResultTests extends IntegrationTest {

    private static final String PASSWORD = "test-password-1";

    @Autowired
    private ApplicationService applications;

    @Test
    @DisplayName("지원자는 안내를 받은 뒤에만 자기 전형 결과를 보고, 다시 열지 않으면 보지 못한다")
    void applicantsSeeOnlyAnnouncedResults() throws Exception {
        TestApi hr = newHr();
        TestFixtures.Posting posting = TestFixtures.publishWithForm(hr, TestFixtures.applicationForm("OPTIONAL",
                TestFixtures.question("q1", "지원 동기", 500)), false);
        String passedEmail = "pass-" + UUID.randomUUID() + "@example.com";
        String failedEmail = "fail-" + UUID.randomUUID() + "@example.com";
        expect(anonymous().multipart(posting.applyPath(), TestFixtures.structuredForm(passedEmail, content())), 201);
        expect(anonymous().multipart(posting.applyPath(), TestFixtures.structuredForm(failedEmail, content())), 201);
        String base = "/api/public/postings/" + posting.postingId() + "/applications";

        // 다시 열지 않은 사람은 결과를 보지 못한다
        expect(anonymous().get(base + "/mine/results"), 401);

        UUID recruitmentId = UUID.fromString(posting.recruitmentId());
        List<ApplicantInfo> applicants = awaitAnalyzed(hr.companyId(), recruitmentId, 2);
        String passedId = applicants.stream().filter(applicant -> applicant.email().equals(passedEmail))
                .findFirst().orElseThrow().applicationId().toString();
        String stage = "/api/stages/" + json(expect(hr.post("/api/recruitments/" + recruitmentId
                + "/posting/close", null), 200)).path("stages").get(0).path("id").asString();
        expect(hr.post(stage + "/decisions", Map.of("applicationIds", List.of(passedId), "decision", "PASS")), 204);
        expect(hr.post(stage + "/confirm", null), 200);
        expect(hr.post(stage + "/notices/prepare", null), 200);

        TestApi passed = anonymous();
        expect(passed.post(base + "/lookup", Map.of("email", passedEmail,
                "password", PASSWORD)), 200);
        TestApi failed = anonymous();
        expect(failed.post(base + "/lookup", Map.of("email", failedEmail,
                "password", PASSWORD)), 200);
        // 확정했어도 안내를 보내기 전에는 결과가 보이지 않는다
        assertThat(json(expect(passed.get(base + "/mine/results"), 200))).isEmpty();
        assertThat(json(expect(failed.get(base + "/mine/results"), 200))).isEmpty();

        expect(hr.post(stage + "/notices/FAIL/send", null), 200);
        awaitSent(hr, stage, "FAIL");
        JsonNode failedResults = json(expect(failed.get(base + "/mine/results"), 200));
        assertThat(failedResults).hasSize(1);
        assertThat(failedResults.get(0).path("result").asString()).isEqualTo("FAIL");
        assertThat(failedResults.get(0).path("stageName").asString()).isNotBlank();
        assertThat(failedResults.get(0).path("finalPass").asBoolean()).isFalse();
        // 합격 안내는 아직 보내지 않았다. 다른 지원자의 결과는 섞이지 않는다
        assertThat(json(expect(passed.get(base + "/mine/results"), 200))).isEmpty();
    }

    private static Map<String, Object> content() {
        return Map.of(
                "careers", List.of(Map.of("company", "한빛정보시스템", "role", "백엔드 개발", "start", "2021.03",
                        "end", "2023.02", "lines", List.of("주문, 결제 서버 개발과 운영"))),
                "projects", List.of(Map.of("name", "결제 API 개편", "where", "한빛정보시스템", "start", "2022.09",
                        "end", "2023.06", "team", "", "lines", List.of("결제 승인 흐름을 비동기 구조로 개편"),
                        "skills", List.of("Java"))),
                "education", List.of(),
                "certificates", List.of(),
                "answers", List.of(Map.of("questionId", "q1", "text", "결제 도메인에서 일하고 싶습니다.")));
    }

    private List<ApplicantInfo> awaitAnalyzed(UUID companyId, UUID recruitmentId, int count)
            throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (Instant.now().isBefore(deadline)) {
            List<ApplicantInfo> found = applications.applicants(companyId, recruitmentId);
            if (found.size() == count && found.stream()
                    .allMatch(applicant -> applicant.analysisStatus() == AnalysisStatus.DONE)) {
                return found;
            }
            Thread.sleep(50);
        }
        throw new AssertionError("Applications were not analyzed in time.");
    }

    private void awaitSent(TestApi hr, String stage, String group) throws Exception {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (Instant.now().isBefore(deadline)) {
            for (JsonNode notice : json(expect(hr.get(stage + "/notices"), 200))) {
                if (notice.path("group").asString().equals(group) && notice.path("status").asString().equals("SENT")) {
                    return;
                }
            }
            Thread.sleep(100);
        }
        throw new AssertionError("The notice was not sent in time.");
    }
}
