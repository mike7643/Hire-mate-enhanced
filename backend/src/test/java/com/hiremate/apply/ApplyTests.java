package com.hiremate.apply;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static com.hiremate.TestFixtures.applicationForm;
import static com.hiremate.TestFixtures.form;
import static com.hiremate.TestFixtures.pdf;
import static com.hiremate.TestFixtures.publish;
import static com.hiremate.TestFixtures.publishBlind;
import static com.hiremate.TestFixtures.publishWithForm;
import static com.hiremate.TestFixtures.question;
import static com.hiremate.TestFixtures.section;
import static com.hiremate.TestFixtures.structuredForm;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.verify;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestApi.FilePart;
import com.hiremate.TestFixtures.Posting;
import com.hiremate.TestMailConfiguration;
import com.hiremate.apply.domain.JobApplicationRepository;
import com.hiremate.file.application.FileStorage;
import com.hiremate.posting.DocumentType;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import tools.jackson.databind.JsonNode;

class ApplyTests extends IntegrationTest {

    @MockitoSpyBean
    private FileStorage storage;

    @MockitoSpyBean
    private DemoApplicantPhotos demoPhotos;

    @Autowired
    private ApplicationService applications;

    @Autowired
    private TestMailConfiguration.RecordingMailClient mail;

    @Autowired
    private JobApplicationRepository applicationRows;

    @Autowired
    private PasswordEncoder passwords;

    @Test
    void storesPhotoAndRestrictsAccessToItsCompany() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        byte[] photo = new byte[] {(byte) 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1};
        Map<String, Object> input = form("photo@example.com", false);
        input.put("photo", new TestApi.FilePart("photo.png", "image/png", photo));
        expect(anonymous().multipart(posting.applyPath(), input), 201);
        String applicationId = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"),
                200)).path("items").get(0).path("applicationId").asString();
        String path = "/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId + "/photo";
        assertThat(hr.getBytes(path).body()).isEqualTo(photo);
        expect(newHr().get(path), 404);
        expect(anonymous().get(path), 401);
    }

    @Test
    void showsExamplePhotoOnlyWhenIdentityIsVisibleAndPhotoIsMissing() throws Exception {
        byte[] example = new byte[] {1, 2, 3, 4};
        for (int i = 0; i < 8; i++) {
            storage.save("example-applicants/" + i + ".png", example);
        }
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        expect(anonymous().multipart(posting.applyPath(), form("example@example.com", false)), 201);
        String applicationId = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"),
                200)).path("items").get(0).path("applicationId").asString();
        String path = "/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId + "/photo";
        expect(hr.get(path), 404);
        doReturn(true).when(demoPhotos).enabled(UUID.fromString(posting.recruitmentId()));
        var response = hr.getBytes(path);
        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(response.body()).isEqualTo(example);
        expect(newHr().get(path), 404);
        expect(anonymous().get(path), 401);

        Posting blind = publishBlind(hr);
        doReturn(true).when(demoPhotos).enabled(UUID.fromString(blind.recruitmentId()));
        expect(anonymous().multipart(blind.applyPath(), form("blind-example@example.com", false)), 201);
        String blindId = json(expect(hr.get("/api/recruitments/" + blind.recruitmentId() + "/applications"),
                200)).path("items").get(0).path("applicationId").asString();
        expect(hr.get("/api/recruitments/" + blind.recruitmentId() + "/applications/" + blindId + "/photo"), 404);
    }

    @Test
    void removesPhotoIfApplicationSubmissionRollsBack() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        Map<String, Object> input = form("rollback-photo@example.com", false);
        input.put("photo", new TestApi.FilePart("photo.png", "image/png",
                new byte[] {(byte) 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a}));
        input.put("resume", new TestApi.FilePart("resume.pdf", "application/pdf", new byte[] {1, 2, 3}));
        expect(anonymous().multipart(posting.applyPath(), input), 400);
        ArgumentCaptor<String> key = ArgumentCaptor.forClass(String.class);
        verify(storage).save(key.capture(), any(byte[].class));
        assertThatThrownBy(() -> storage.load(key.getValue())).isInstanceOf(java.io.UncheckedIOException.class);
    }

    @Test
    void rejectsPhotosForBlindPostingsAndInvalidImages() throws Exception {
        TestApi hr = newHr();
        Map<String, Object> input = form("photo-invalid@example.com", false);
        input.put("photo", new TestApi.FilePart("photo.png", "image/png", new byte[] {1, 2, 3}));
        expect(anonymous().multipart(publish(hr, false).applyPath(), input), 400);
        input.put("photo", new TestApi.FilePart("photo.png", "image/png",
                new byte[] {(byte) 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a}));
        expect(anonymous().multipart(publishBlind(hr).applyPath(), input), 400);
    }

    @Test
    @DisplayName("블라인드 채용은 마지막 전형 결과를 확정하기 전까지 이름을 가리고(영문 이력서의 이름도), 이메일 · 연락처는 그대로 준다")
    void hidesIdentityForBlindPostingUntilFinalResult() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishBlind(hr, "");
        Map<String, Object> form = form("blind-name@example.com", false);
        // 이름 칸은 한글이고 이력서는 영문이다
        form.put("name", "노유나");
        form.put("resume", new TestApi.FilePart("resume.pdf", "application/pdf",
                pdf("Yuna Noh. Contact blind-name@example.com or 010-1234-5678. Java Spring payment 5 years")));
        expect(anonymous().multipart(posting.applyPath(), form), 201);
        UUID recruitmentId = UUID.fromString(posting.recruitmentId());

        ApplicantInfo info = applications.applicants(hr.companyId(), recruitmentId).getFirst();
        assertThat(info.name()).isEqualTo("1번 지원자");
        assertThat(info.email()).isEqualTo("blind-name@example.com");
        ApplicantDetail detail = applications.detail(hr.companyId(), info.applicationId());
        assertThat(detail.phone()).isEqualTo("010-0000-0000");
        assertThat(detail.documents().getFirst().text())
                .contains("○○○. Contact blind-name@example.com or 010-1234-5678.", "Java Spring")
                .doesNotContain("Yuna", "Noh");
        // 파일 이름에도 지원자 이름이 들어 있곤 해서, 보이는 이름과 내려받는 이름을 바꾼다
        assertThat(detail.documents().getFirst().fileName()).isEqualTo("1번 지원자_이력서.pdf");
        String download = hr.getBytes("/api/recruitments/" + recruitmentId + "/applications/" + info.applicationId()
                + "/documents/RESUME").headers().firstValue("Content-Disposition").orElseThrow();
        assertThat(download).doesNotContain("resume.pdf");
        // 원본에 이름이 있는 서류는 열면 이름이 보인다고 안내한다 (영문으로 쓴 이름도 센다)
        assertThat(applications.originalsWithName(hr.companyId(), info.applicationId()))
                .containsExactly(DocumentType.RESUME);
        // 저장한 본문은 가리기 전 글이라, 실제 이름으로 찾으면 찾지 못한다
        assertThat(applications.searchDocuments(hr.companyId(), recruitmentId, "Java")).hasSize(1);
        assertThat(applications.searchDocuments(hr.companyId(), recruitmentId, "Yuna Noh")).isEmpty();
        assertThat(json(expect(hr.get("/api/recruitments/" + recruitmentId + "/applications"), 200))
                .path("items").get(0).path("name").asString()).isEqualTo("1번 지원자");

        // 접수 확인 메일은 지원자 본인에게 가는 메일이라 실제 이메일로 보낸다
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (mail.sent.stream().noneMatch(sent -> sent.startsWith("blind-name@example.com|"))
                && Instant.now().isBefore(deadline)) {
            Thread.sleep(100);
        }
        assertThat(mail.sent).anyMatch(sent -> sent.startsWith("blind-name@example.com|"));

        // 전형을 시작해도 가리고, 마지막 전형 결과를 확정하면 최종 합격자 처리를 위해 이름을 보인다
        JsonNode progress = json(expect(hr.post("/api/recruitments/" + recruitmentId + "/posting/close", null), 200));
        assertThat(progress.path("stages").size()).isEqualTo(1);
        assertThat(applications.applicants(hr.companyId(), recruitmentId).getFirst().name()).isEqualTo("1번 지원자");
        expect(hr.post("/api/stages/" + progress.path("stages").get(0).path("id").asString() + "/confirm", null), 200);
        ApplicantInfo revealed = applications.applicants(hr.companyId(), recruitmentId).getFirst();
        assertThat(revealed.name()).isEqualTo("노유나");
        assertThat(revealed.email()).isEqualTo("blind-name@example.com");
    }

    @Test
    @DisplayName("지원서를 접수하면 PDF 본문을 추출해 분석하고, 같은 이메일은 다시 지원할 수 없다")
    void submitsApplicationAndAnalyzesIt() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        TestApi applicant = anonymous();

        JsonNode submitted = json(expect(applicant.multipart(posting.applyPath(), form("yumin@example.com", true)),
                201));
        assertThat(submitted.path("applicationNo").asInt()).isEqualTo(1);
        expect(applicant.multipart(posting.applyPath(), form("YUMIN@example.com", true)), 409);

        Map<String, Object> missingCoverLetter = form("other@example.com", true);
        missingCoverLetter.remove("coverLetter");
        expect(applicant.multipart(posting.applyPath(), missingCoverLetter), 400);
        Map<String, Object> notPdf = form("third@example.com", true);
        notPdf.put("resume", new TestApi.FilePart("resume.pdf", "application/pdf", new byte[] {1, 2, 3}));
        expect(applicant.multipart(posting.applyPath(), notPdf), 400);

        JsonNode list = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"), 200));
        assertThat(list.path("total").asLong()).isEqualTo(1);
        assertThat(list.path("items").get(0).path("documents").toString()).contains("RESUME", "COVER_LETTER");
        String applicationId = list.path("items").get(0).path("applicationId").asString();

        ApplicantInfo analyzed = awaitAnalysis(hr.companyId(), posting.recruitmentId());
        assertThat(analyzed.analysisStatus()).isEqualTo(AnalysisStatus.DONE);
        assertThat(applications.detail(hr.companyId(), UUID.fromString(applicationId)).documents().getFirst().text())
                .contains("Java");

        byte[] pdf = hr.getBytes("/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId
                + "/documents/RESUME").body();
        assertThat(new String(pdf, 0, 5)).isEqualTo("%PDF-");
        expect(newHr().get("/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId
                + "/documents/RESUME"), 404);
    }

    @Test
    @DisplayName("블라인드 채용이면 서류 본문의 학교 이름을 가려 저장하고, 원본 PDF는 그대로 둔다")
    void masksSchoolNamesForBlindPosting() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishBlind(hr);
        Map<String, Object> form = form("blind@example.com", false);
        byte[] resume = pdf("Graduated from Hanbit University. Java Spring payment 5 years");
        form.put("resume", new TestApi.FilePart("resume.pdf", "application/pdf", resume));
        expect(anonymous().multipart(posting.applyPath(), form), 201);

        String applicationId = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"),
                200)).path("items").get(0).path("applicationId").asString();
        assertThat(applications.detail(hr.companyId(), UUID.fromString(applicationId)).documents().getFirst().text())
                .contains("Graduated from ○○학교", "Java Spring")
                .doesNotContain("Hanbit");
        assertThat(hr.getBytes("/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId
                + "/documents/RESUME").body()).isEqualTo(resume);
    }

    @Test
    @DisplayName("PDF 지원서의 상세에는 카드가 없다")
    void pdfDetailHasNoCards() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishBlind(hr);
        Map<String, Object> form = form("pdfcards@example.com", false);
        form.put("resume", new TestApi.FilePart("resume.pdf", "application/pdf", pdf("Java Spring payment")));
        expect(anonymous().multipart(posting.applyPath(), form), 201);

        assertThat(applications.detail(hr.companyId(), onlyApplication(hr, posting)).content()).isNull();
    }

    @Test
    @DisplayName("블라인드 채용이면 제출 전에 서류에서 찾은 학교 이름을 알려 주고, 블라인드가 아니면 보지 않는다")
    void checksSchoolNamesBeforeSubmitOnlyForBlindPosting() throws Exception {
        TestApi hr = newHr();
        Map<String, Object> files = Map.of(
                "resume", new TestApi.FilePart("resume.pdf", "application/pdf",
                        pdf("Graduated from Hanbit University. Java Spring payment 5 years")),
                "coverLetter", new TestApi.FilePart("cover.pdf", "application/pdf", pdf("Collaboration story")));

        Posting blind = publishBlind(hr);
        JsonNode found = json(expect(anonymous().multipart(blind.applyPath() + "/school-check", files), 200))
                .path("documents");
        assertThat(found.size()).isEqualTo(1);
        assertThat(found.get(0).path("type").asString()).isEqualTo("RESUME");
        assertThat(found.get(0).path("names")).extracting(JsonNode::asString).containsExactly("Hanbit University");

        Posting open = publish(hr, false);
        assertThat(json(expect(anonymous().multipart(open.applyPath() + "/school-check", files), 200))
                .path("documents")).isEmpty();
    }

    @Test
    @DisplayName("공고에서 필수로 정한 포트폴리오가 없으면 접수하지 않고, 마감한 공고는 받지 않는다")
    void enforcesRequiredPortfolioAndClosedPostings() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, true);
        TestApi applicant = anonymous();

        expect(applicant.multipart(posting.applyPath(), form("a@example.com", false)), 400);
        expect(applicant.multipart(posting.applyPath(), form("a@example.com", true)), 201);

        expect(hr.post("/api/recruitments/" + posting.recruitmentId() + "/posting/close", null), 200);
        expect(applicant.multipart(posting.applyPath(), form("b@example.com", true)), 409);
    }

    @Test
    @DisplayName("분석에 실패한 지원서만 다시 분석을 요청할 수 있고, 다시 분석하면 결과가 기록된다")
    void retriesOnlyFailedAnalysis() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);
        expect(anonymous().multipart(posting.applyPath(), form("retry@example.com", false)), 201);
        ApplicantInfo analyzed = awaitAnalysis(hr.companyId(), posting.recruitmentId());
        String retry = "/api/recruitments/" + posting.recruitmentId() + "/applications/" + analyzed.applicationId()
                + "/analysis";
        expect(hr.post(retry, null), 409);

        applications.markAnalysisFailed(analyzed.applicationId());
        expect(newHr().post(retry, null), 404);
        expect(hr.post(retry, null), 202);

        assertThat(awaitAnalysis(hr.companyId(), posting.recruitmentId()).analysisStatus())
                .isEqualTo(AnalysisStatus.DONE);
    }

    private ApplicantInfo awaitAnalysis(UUID companyId, String recruitmentId) throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(15));
        while (Instant.now().isBefore(deadline)) {
            List<ApplicantInfo> found = applications.applicants(companyId, UUID.fromString(recruitmentId));
            if (!found.isEmpty() && found.getFirst().analysisStatus() != AnalysisStatus.PENDING) {
                return found.getFirst();
            }
            Thread.sleep(200);
        }
        throw new AssertionError("Analysis did not finish.");
    }

    @Test
    @DisplayName("구성이 있는 공고는 파일 없이 공통 칸 지원서를 받고, 칸을 이력서 · 포트폴리오 · 자기소개서 서류로 그려 둔다")
    void submitsStructuredApplication() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);

        expect(anonymous().multipart(posting.applyPath(), structuredForm("slot@example.com", content())), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, posting));
        assertThat(detail.documents()).extracting(ApplicantDocument::type)
                .containsExactly(DocumentType.RESUME, DocumentType.COVER_LETTER, DocumentType.PORTFOLIO);
        assertThat(detail.documents()).allSatisfy(document -> assertThat(document.fileId()).isNull());
        assertThat(detail.documents().get(0).text()).contains("한빛정보시스템 · 백엔드 개발 · 2021.03 ~ 2023.02");
        assertThat(detail.documents().get(1).text()).contains("지원 동기", "결제 도메인에서 일하고 싶습니다.");
        assertThat(detail.documents().get(2).text()).contains("기술 · 도구: Java, Kafka");
        assertThat(detail.certificates()).isEqualTo("정보처리기사 (2020.11)");
    }

    @Test
    @DisplayName("공통 칸 지원서의 상세에는 지원자가 제출한 카드가 함께 온다")
    void detailCarriesSubmittedCards() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        expect(anonymous().multipart(posting.applyPath(), structuredForm("cards@example.com", content())), 201);

        ApplicationContent cards = applications.detail(hr.companyId(), onlyApplication(hr, posting)).content();

        assertThat(cards).isNotNull();
        assertThat(cards.projects().getFirst().name()).isEqualTo("결제 API 개편");
        assertThat(cards.projects().getFirst().skills()).containsExactly("Java", "Kafka");
        assertThat(cards.careers().getFirst().start()).isEqualTo("2021.03");
    }

    @Test
    @DisplayName("블라인드 채용이면 상세의 카드도 서류와 같이 학교 이름을 가린다")
    void blindDetailMasksCards() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), true);
        Map<String, Object> project = Map.of("name", "캡스톤 결제 앱", "where", "한빛대학교", "start", "2020.03",
                "end", "2020.12", "team", "", "lines", List.of("한빛대학교 캡스톤에서 결제 앱 개발"),
                "skills", List.of("Java"));
        expect(anonymous().multipart(posting.applyPath(), structuredForm("blindcards@example.com",
                with(content(), "projects", List.of(project)))), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, posting));
        ApplicationContent.Project masked = detail.content().projects().getFirst();
        String portfolio = detail.documents().stream()
                .filter(document -> document.type() == DocumentType.PORTFOLIO)
                .findFirst().orElseThrow().text();

        assertThat(masked.where()).isEqualTo("○○학교");
        assertThat(masked.lines().getFirst()).doesNotContain("한빛대학교");
        assertThat(portfolio).contains("소속: " + masked.where(), "- " + masked.lines().getFirst());
    }

    @Test
    @DisplayName("공통 칸 지원서는 8자 이상 비밀번호를 받아 해시만 저장한다")
    void storesPasswordHashForStructuredApplication() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> missing = structuredForm("nopass@example.com", content());
        missing.remove("password");
        Map<String, Object> shortPassword = structuredForm("short@example.com", content());
        shortPassword.put("password", "1234567");

        expect(anonymous().multipart(posting.applyPath(), missing), 400);
        expect(anonymous().multipart(posting.applyPath(), shortPassword), 400);
        expect(anonymous().multipart(posting.applyPath(), structuredForm("pass@example.com", content())), 201);

        String hash = applicationRows.findById(onlyApplication(hr, posting)).orElseThrow().getPasswordHash();
        assertThat(hash).isNotBlank().doesNotContain("test-password-1");
        assertThat(passwords.matches("test-password-1", hash)).isTrue();
    }

    @Test
    @DisplayName("공통 칸 지원서에 올린 원본 PDF는 그 서류의 원본으로 남고, 서류 본문은 지원서 칸이다")
    void keepsOriginalFileOnStructuredDocument() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> input = structuredForm("original@example.com", content());
        byte[] resume = pdf("Original resume text only in the PDF");
        input.put("resume", new TestApi.FilePart("이력서.pdf", "application/pdf", resume));

        expect(anonymous().multipart(posting.applyPath(), input), 201);

        UUID applicationId = onlyApplication(hr, posting);
        ApplicantDocument document = applications.detail(hr.companyId(), applicationId).documents().getFirst();
        assertThat(document.type()).isEqualTo(DocumentType.RESUME);
        assertThat(document.fileId()).isNotNull();
        assertThat(document.text()).contains("한빛정보시스템").doesNotContain("Original resume");
        assertThat(hr.getBytes("/api/recruitments/" + posting.recruitmentId() + "/applications/" + applicationId
                + "/documents/RESUME").body()).isEqualTo(resume);
    }

    @Test
    @DisplayName("구성에 맞지 않는 공통 칸 지원서는 받지 않고 아무것도 저장하지 않는다")
    void rejectsContentOutsideForm() throws Exception {
        TestApi hr = newHr();
        Posting optional = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, true, false),
                section("PROJECT", true, false, false), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false),
                section("LANGUAGE", false, false, false)), "OPTIONAL",
                question("q1", "지원 동기", 500)), false);
        Posting none = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, true, false),
                section("PROJECT", true, false, false), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false),
                section("LANGUAGE", false, false, false)), "NONE",
                question("q1", "지원 동기", 500)), false);
        Posting required = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, true, false),
                section("PROJECT", true, false, false), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false),
                section("LANGUAGE", false, false, false)), "REQUIRED",
                question("q1", "지원 동기", 500)), false);
        Map<String, Object> project = Map.of("name", "결제 API 개편", "where", "", "start", "2022.09", "end", "2023.06",
                "team", "", "lines", List.of("개편"), "skills", List.of());
        FilePart file = new TestApi.FilePart("resume.pdf", "application/pdf", pdf("Java"));
        // 이 구성은 기술 · 도구 칸이 꺼져 있어, 기술 없는 프로젝트로 맞춘 지원서에서 위반 하나씩만 바꾼다
        Map<String, Object> valid = with(content(), "projects", List.of(project));

        rejected(optional, withAnswers(valid, List.of(Map.of("questionId", "q9", "text", "답"))));
        rejected(optional, withAnswers(valid, List.of()));
        rejected(optional, withAnswers(valid, List.of(Map.of("questionId", "q1", "text", "가".repeat(501)))));
        rejected(optional, with(valid, "education", List.of(Map.of("school", "한빛대학교", "major", "",
                "degree", "", "start", "", "end", ""))));
        rejected(optional, with(valid, "careers", List.of()));
        rejected(optional, with(valid, "careers", List.of(career("2023.13", null))));
        rejected(optional, with(valid, "careers", List.of(career("2023.03", "2022.01"))));
        rejected(optional, with(with(valid, "projects", List.of(Map.of("name", "결제 API 개편", "where", "",
                "start", "2022.09", "end", "2023.06", "team", "", "lines", List.of(), "skills", List.of("Java")))),
                "careers", List.of(career("2021.03", null))));
        Map<String, Object> withFile = structuredForm("file@example.com", valid);
        withFile.put("resume", file);
        expect(anonymous().multipart(none.applyPath(), withFile), 400);
        expect(anonymous().multipart(required.applyPath(), structuredForm("nofile@example.com", valid)), 400);
        Map<String, Object> coverLetter = structuredForm("cover@example.com", valid);
        coverLetter.put("coverLetter", file);
        expect(anonymous().multipart(optional.applyPath(), coverLetter), 400);
        Map<String, Object> noContent = structuredForm("nocontent@example.com", valid);
        noContent.remove("content");
        expect(anonymous().multipart(optional.applyPath(), noContent), 400);

        for (Posting posting : List.of(optional, none, required)) {
            assertThat(json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications"), 200))
                    .path("total").asLong()).isZero();
        }
        // 각 경우는 위반 하나만 다르다: 고치지 않은 기본 지원서는 받는다
        expect(anonymous().multipart(optional.applyPath(), structuredForm("valid@example.com", valid)), 201);
    }

    @Test
    @DisplayName("구성이 없는 공고는 지금처럼 PDF 이력서 · 자기소개서로 받는다")
    void legacyPostingStillTakesPdfApplication() throws Exception {
        TestApi hr = newHr();
        Posting posting = publish(hr, false);

        expect(anonymous().multipart(posting.applyPath(), form("legacy@example.com", false)), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, posting));
        assertThat(detail.documents()).extracting(ApplicantDocument::type)
                .containsExactly(DocumentType.RESUME, DocumentType.COVER_LETTER);
        assertThat(detail.documents()).allSatisfy(document -> assertThat(document.fileId()).isNotNull());
        assertThat(detail.documents().getFirst().text()).contains("Java Spring payment");
        expect(anonymous().multipart(posting.applyPath(), structuredForm("slots@example.com", content())), 400);
    }

    @Test
    @DisplayName("블라인드 채용의 공통 칸 지원서도 학교 이름을 가려 저장한다")
    void blindStructuredApplicationMasksSchools() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), true);

        expect(anonymous().multipart(posting.applyPath(), structuredForm("blindslot@example.com",
                withAnswers(content(), List.of(Map.of("questionId", "q1", "text", "한빛대학교 졸업 후 결제 개발"))))), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, posting));
        String coverLetter = detail.documents().stream()
                .filter(document -> document.type() == DocumentType.COVER_LETTER)
                .findFirst().orElseThrow().text();
        assertThat(coverLetter).contains("○○학교 졸업 후 결제 개발").doesNotContain("한빛대학교");
    }

    @Test
    @DisplayName("블라인드 채용의 공통 칸 지원서에 붙인 원본 파일은 열면 이름이 보일 수 있다고 알린다")
    void blindStructuredOriginalCountsAsShowingName() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), true);
        Map<String, Object> input = structuredForm("blindoriginal@example.com", content());
        input.put("resume", new TestApi.FilePart("이력서.pdf", "application/pdf", pdf("Resume Java Spring")));

        expect(anonymous().multipart(posting.applyPath(), input), 201);

        // 서류 본문은 지원서 칸이라 이름이 없지만, 원본 PDF는 글을 읽지 않아 이름이 있는지 모른다
        assertThat(applications.originalsWithName(hr.companyId(), onlyApplication(hr, posting)))
                .containsExactly(DocumentType.RESUME);
    }

    @Test
    @DisplayName("원본 파일이 없는 서류는 원본을 내려받을 수 없다")
    void documentWithoutFileHasNoOriginal() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        expect(anonymous().multipart(posting.applyPath(), structuredForm("nooriginal@example.com", content())), 201);
        UUID applicationId = onlyApplication(hr, posting);

        JsonNode missing = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/applications/"
                + applicationId + "/documents/COVER_LETTER"), 404));
        assertThat(missing.path("code").asString()).isEqualTo("DOCUMENT_NOT_FOUND");
    }

    @Test
    @DisplayName("원본 파일만 있고 칸이 빈 서류는 AI가 읽을 글이 없어 분석과 Chat 자료에서 뺀다")
    void analysisSkipsBlankDocuments() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> input = structuredForm("blankportfolio@example.com", with(content(), "projects",
                List.of()));
        input.put("portfolio", new TestApi.FilePart("portfolio.pdf", "application/pdf", pdf("Portfolio original")));
        expect(anonymous().multipart(posting.applyPath(), input), 201);
        UUID applicationId = onlyApplication(hr, posting);

        assertThat(applications.detail(hr.companyId(), applicationId).documents()).extracting(ApplicantDocument::type)
                .contains(DocumentType.PORTFOLIO);
        assertThat(applications.detailForAnalysis(applicationId).documents()).extracting(ApplicantDocument::type)
                .containsExactly(DocumentType.RESUME, DocumentType.COVER_LETTER);
        assertThat(applications.documents(hr.companyId(), UUID.fromString(posting.recruitmentId()))
                .get(applicationId)).extracting(ApplicantDocument::type)
                .containsExactly(DocumentType.RESUME, DocumentType.COVER_LETTER);
    }

    @Test
    @DisplayName("카드 출처는 지원서와 함께 남고, 이력서에서 읽은 프로젝트는 이력서 서류에 그린다")
    void contentKeepsCardSource() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> project = Map.of("name", "주문 서버 이전", "where", "", "start", "2022.01",
                "end", "2022.06", "team", "", "lines", List.of("주문 서버를 새 클러스터로 이전"), "skills", List.of(),
                "source", Map.of("kind", "RESUME", "pages", List.of(1, 1)));
        Map<String, Object> input = structuredForm("source@example.com", with(content(), "projects", List.of(project)));
        input.put("resume", new TestApi.FilePart("이력서.pdf", "application/pdf", pdf("Resume")));

        expect(anonymous().multipart(posting.applyPath(), input), 201);

        UUID applicationId = onlyApplication(hr, posting);
        ApplicationContent saved = applicationRows.findById(applicationId).orElseThrow().getContent();
        assertThat(saved.projects().getFirst().source())
                .isEqualTo(new CardSource(CardSource.Kind.RESUME, List.of(1)));
        assertThat(saved.careers().getFirst().source()).isNull();
        List<ApplicantDocument> documents = applications.detail(hr.companyId(), applicationId).documents();
        assertThat(documents.getFirst().text()).contains("주문 서버 이전");
        assertThat(documents).extracting(ApplicantDocument::type).doesNotContain(DocumentType.PORTFOLIO);
    }

    @Test
    @DisplayName("경험기술서는 선택으로 받고, 거기서 읽은 프로젝트는 경험기술서 서류에 그리고 원본을 열 수 있다")
    void acceptsAnExperienceStatement() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> project = Map.of("name", "주문 서버 이전", "where", "", "start", "2022.01",
                "end", "2022.06", "team", "",
                "lines", List.of("[경험기술서 1쪽 그림 설명] 주문이 새 클러스터로 이어지는 흐름도."), "skills", List.of(),
                "source", Map.of("kind", "EXPERIENCE", "pages", List.of(1)));
        Map<String, Object> input = structuredForm("experience@example.com",
                with(content(), "projects", List.of(project)));
        input.put("experience", new TestApi.FilePart("경험기술서.pdf", "application/pdf", pdf("Experience")));

        expect(anonymous().multipart(posting.applyPath(), input), 201);

        UUID applicationId = onlyApplication(hr, posting);
        List<ApplicantDocument> documents = applications.detail(hr.companyId(), applicationId).documents();
        assertThat(documents).extracting(ApplicantDocument::type).containsExactly(DocumentType.RESUME,
                DocumentType.COVER_LETTER, DocumentType.EXPERIENCE);
        assertThat(documents.getLast().text()).contains("주문 서버 이전", "1쪽 그림 설명");
        assertThat(applications.documentContent(hr.companyId(), UUID.fromString(posting.recruitmentId()),
                applicationId, DocumentType.EXPERIENCE).info().originalName()).isEqualTo("경험기술서.pdf");
    }

    @Test
    @DisplayName("함께 올리지 않은 파일이나 그 파일에 없는 쪽을 가리키는 출처, 쪽이 있는 대화 출처는 받지 않는다")
    void rejectsInvalidCardSource() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        FilePart resume = new TestApi.FilePart("이력서.pdf", "application/pdf", pdf("Resume"));

        for (Map<String, ?> source : List.<Map<String, ?>>of(Map.of("kind", "PORTFOLIO", "pages", List.of(1)),
                Map.of("kind", "RESUME", "pages", List.of(2)), Map.of("kind", "RESUME", "pages", List.of(0)),
                Map.of("kind", "CHAT", "pages", List.of(1)), Map.of("pages", List.of()))) {
            Map<String, Object> career = new HashMap<>(career("2021.03", null));
            career.put("source", source);
            Map<String, Object> input = structuredForm("badsource" + UUID.randomUUID() + "@example.com",
                    with(content(), "careers", List.of(career)));
            input.put("resume", resume);
            expect(anonymous().multipart(posting.applyPath(), input), 400);
        }
        Map<String, Object> career = new HashMap<>(career("2021.03", null));
        career.put("source", Map.of("kind", "RESUME", "pages", List.of(1)));
        Map<String, Object> valid = structuredForm("goodsource@example.com", with(content(), "careers",
                List.of(career)));
        valid.put("resume", resume);
        expect(anonymous().multipart(posting.applyPath(), valid), 201);
    }

    @Test
    @DisplayName("교육, 활동 카드는 켠 칸에서만 받고, 이름, 기관, 기간, 개수 상한을 지키며, 이력서 서류에 그린다")
    void checksAndDrawsActivities() throws Exception {
        TestApi hr = newHr();
        Posting on = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Posting off = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, false, false),
                section("PROJECT", true, false, true), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false),
                section("LANGUAGE", false, false, false)), "OPTIONAL",
                question("q1", "지원 동기", 500)), false);
        Map<String, Object> activity = activity("가상 백엔드 과정", "가상 교육원", "2025.01");

        rejected(off, with(content(), "activities", List.of(activity)));
        rejected(on, with(content(), "activities", List.of(activity("", "가상 교육원", "2025.01"))));
        rejected(on, with(content(), "activities", List.of(activity("가".repeat(101), "", "2025.01"))));
        rejected(on, with(content(), "activities", List.of(activity("가상 백엔드 과정", "가".repeat(51), "2025.01"))));
        rejected(on, with(content(), "activities", List.of(activity("가상 백엔드 과정", "", "2025.13"))));
        rejected(on, with(content(), "activities", java.util.Collections.nCopies(21, activity)));
        expect(anonymous().multipart(on.applyPath(), structuredForm("activity@example.com",
                with(content(), "activities", List.of(activity)))), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, on));
        assertThat(detail.content().activities()).extracting(ApplicationContent.Activity::name)
                .containsExactly("가상 백엔드 과정");
        assertThat(detail.documents().getFirst().text()).contains("교육, 활동", "가상 백엔드 과정", "가상 교육원",
                "2025.01 ~ 2025.06", "- 팀 프로젝트로 주문 API를 만들었습니다.");
    }

    @Test
    @DisplayName("어학 카드는 켠 칸에서만 받고, 이름, 점수, 취득 시기, 개수 상한을 지키며, 자격증 글에 점수를 적는다")
    void checksLanguages() throws Exception {
        TestApi hr = newHr();
        Posting on = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Posting off = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, false, false),
                section("PROJECT", true, false, true), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false),
                section("LANGUAGE", false, false, false)), "OPTIONAL", question("q1", "지원 동기", 500)), false);
        Map<String, Object> toeic = language("TOEIC", "900", "2025.03");

        rejected(off, with(content(), "languages", List.of(toeic)));
        rejected(on, with(content(), "languages", List.of(language("", "900", "2025.03"))));
        rejected(on, with(content(), "languages", List.of(language("가".repeat(101), "900", "2025.03"))));
        rejected(on, with(content(), "languages", List.of(language("TOEIC", "9".repeat(51), "2025.03"))));
        rejected(on, with(content(), "languages", List.of(language("TOEIC", "900", "2025.13"))));
        rejected(on, with(content(), "languages", java.util.Collections.nCopies(11, toeic)));
        expect(anonymous().multipart(on.applyPath(), structuredForm("language@example.com",
                with(content(), "languages", List.of(toeic, Map.of("name", "OPIc"))))), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, on));
        assertThat(detail.content().languages()).containsExactly(
                new ApplicationContent.Language("TOEIC", "900", "2025.03", null),
                new ApplicationContent.Language("OPIc", null, null, null));
        assertThat(detail.certificates()).isEqualTo("정보처리기사 (2020.11)\nTOEIC 900 (2025.03)\nOPIc");
    }

    @Test
    @DisplayName("수상 카드는 켠 칸에서만 받고, 이름, 기관, 시기, 개수 상한을 지키며, 이력서 서류에 그린다")
    void checksAndDrawsAwards() throws Exception {
        TestApi hr = newHr();
        Posting on = publishWithForm(hr, applicationForm("OPTIONAL", question("q1", "지원 동기", 500)), false);
        Posting off = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, false, false),
                section("PROJECT", true, false, true), section("EDUCATION", false, false, false),
                section("ACTIVITY", true, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false), section("LANGUAGE", false, false, false)), "OPTIONAL",
                question("q1", "지원 동기", 500)), false);
        Map<String, Object> award = award("가상 해커톤 대상", "가상 협회", "2024.05");

        rejected(off, with(content(), "awards", List.of(award)));
        rejected(on, with(content(), "awards", List.of(award("", "가상 협회", "2024.05"))));
        rejected(on, with(content(), "awards", List.of(award("가상 해커톤 대상", "가".repeat(51), "2024.05"))));
        rejected(on, with(content(), "awards", List.of(award("가상 해커톤 대상", "", "2024.13"))));
        rejected(on, with(content(), "awards", java.util.Collections.nCopies(21, award)));
        expect(anonymous().multipart(on.applyPath(), structuredForm("award@example.com",
                with(content(), "awards", List.of(award)))), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, on));
        assertThat(detail.content().awards()).containsExactly(new ApplicationContent.Award("가상 해커톤 대상", "가상 협회",
                "2024.05", List.of("주문 챗봇을 만들었습니다."), null));
        assertThat(detail.documents().getFirst().text())
                .contains("수상\n가상 해커톤 대상 · 가상 협회 · 2024.05\n- 주문 챗봇을 만들었습니다.");
    }

    @Test
    @DisplayName("쪽 문서는 함께 올린 파일의 쪽만 받아 그 서류로 그리고, 필수인 프로젝트 칸을 대신한다")
    void takesPageDocumentsOfUploadedFiles() throws Exception {
        TestApi hr = newHr();
        Posting posting = publishWithForm(hr, applicationForm(List.of(section("CAREER", true, false, false),
                section("PROJECT", true, true, true), section("EDUCATION", false, false, false),
                section("ACTIVITY", false, false, false), section("AWARD", false, false, false),
                section("CERTIFICATE", true, false, false), section("LANGUAGE", false, false, false)), "OPTIONAL",
                question("q1", "지원 동기", 500)), false);
        FilePart file = new TestApi.FilePart("포트폴리오.pdf", "application/pdf", pdf("Portfolio"));
        Map<String, Object> none = with(content(), "projects", List.of());

        rejected(posting, none);
        rejected(posting, with(none, "documents", List.of(pages("PORTFOLIO", 1, "## 정산 배치"))));
        for (Map<String, Object> document : List.of(pages("PORTFOLIO", 2, "## 정산 배치"),
                pages("EXPERIENCE", 1, "## 정산 배치"), pages("RESUME", 1, "## 정산 배치"),
                pages("PORTFOLIO", 1, "가".repeat(10_001)), pages("PORTFOLIO", 1, "  "))) {
            Map<String, Object> input = structuredForm("pages" + UUID.randomUUID() + "@example.com",
                    with(none, "documents", List.of(document)));
            input.put("portfolio", file);
            expect(anonymous().multipart(posting.applyPath(), input), 400);
        }
        Map<String, Object> input = structuredForm("pages@example.com",
                with(none, "documents", List.of(pages("PORTFOLIO", 1, "## 정산 배치\n\n- 처리 시간을 줄였습니다."))));
        input.put("portfolio", file);
        expect(anonymous().multipart(posting.applyPath(), input), 201);

        ApplicantDetail detail = applications.detail(hr.companyId(), onlyApplication(hr, posting));
        assertThat(detail.documents()).filteredOn(document -> document.type() == DocumentType.PORTFOLIO)
                .extracting(ApplicantDocument::text).containsExactly("포트폴리오\n정산 배치\n- 처리 시간을 줄였습니다.");
    }

    private static Map<String, Object> pages(String type, int number, String text) {
        return Map.of("type", type, "pages", List.of(Map.of("number", number, "text", text)));
    }

    private static Map<String, Object> award(String name, String where, String date) {
        return Map.of("name", name, "where", where, "date", date, "lines", List.of("주문 챗봇을 만들었습니다."));
    }

    private static Map<String, Object> language(String name, String score, String date) {
        return Map.of("name", name, "score", score, "date", date);
    }

    private static Map<String, Object> activity(String name, String where, String start) {
        return Map.of("name", name, "where", where, "start", start, "end", "2025.06",
                "lines", List.of("팀 프로젝트로 주문 API를 만들었습니다."));
    }

    private void rejected(Posting posting, Map<String, Object> content) throws Exception {
        expect(anonymous().multipart(posting.applyPath(),
                structuredForm("reject" + UUID.randomUUID() + "@example.com", content)), 400);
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

    private static Map<String, Object> career(String start, String end) {
        Map<String, Object> career = new HashMap<>(Map.of("company", "한빛정보시스템", "role", "백엔드 개발",
                "start", start, "lines", List.of()));
        career.put("end", end);
        return career;
    }

    private static Map<String, Object> with(Map<String, Object> content, String key, Object value) {
        Map<String, Object> changed = new HashMap<>(content);
        changed.put(key, value);
        return changed;
    }

    private static Map<String, Object> withAnswers(Map<String, Object> content, Object answers) {
        return with(content, "answers", answers);
    }

    @Test
    @DisplayName("같은 채용에 동시에 들어온 지원은 모두 접수하고 지원번호가 겹치지 않는다")
    void acceptsSimultaneousApplicationsWithDistinctNumbers() throws Exception {
        Posting posting = publish(newHr(), false);
        List<Callable<HttpResponse<String>>> submissions = new ArrayList<>();
        for (int index = 0; index < 8; index++) {
            Map<String, Object> form = form("together-" + index + "@example.com", false);
            submissions.add(() -> anonymous().multipart(posting.applyPath(), form));
        }

        List<Integer> numbers = new ArrayList<>();
        try (ExecutorService pool = Executors.newFixedThreadPool(submissions.size())) {
            for (Future<HttpResponse<String>> response : pool.invokeAll(submissions)) {
                numbers.add(json(expect(response.get(), 201)).path("applicationNo").asInt());
            }
        }

        assertThat(numbers).containsExactlyInAnyOrder(1, 2, 3, 4, 5, 6, 7, 8);
    }

    @Test
    @DisplayName("같은 이메일로 동시에 지원하면 하나만 접수하고 나머지는 이미 지원했다고 알린다")
    void acceptsOnlyOneOfSimultaneousApplicationsWithTheSameEmail() throws Exception {
        Posting posting = publish(newHr(), false);
        Map<String, Object> form = form("twice@example.com", false);
        List<Callable<HttpResponse<String>>> submissions = new ArrayList<>();
        for (int index = 0; index < 4; index++) {
            submissions.add(() -> anonymous().multipart(posting.applyPath(), form));
        }

        List<Integer> statuses = new ArrayList<>();
        try (ExecutorService pool = Executors.newFixedThreadPool(submissions.size())) {
            for (Future<HttpResponse<String>> response : pool.invokeAll(submissions)) {
                statuses.add(response.get().statusCode());
                if (response.get().statusCode() != 201) {
                    assertThat(json(response.get()).path("code").asString()).isEqualTo("ALREADY_APPLIED");
                }
            }
        }

        assertThat(statuses).containsExactlyInAnyOrder(201, 409, 409, 409);
    }
}
