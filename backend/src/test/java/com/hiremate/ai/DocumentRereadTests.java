package com.hiremate.ai;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static com.hiremate.TestFixtures.pdf;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures;
import com.hiremate.apply.AnalysisStatus;
import com.hiremate.apply.ApplicantDocument;
import com.hiremate.apply.ApplicantInfo;
import com.hiremate.apply.ApplicationAnalysis;
import com.hiremate.apply.ApplicationService;
import com.hiremate.apply.DocumentNormalizationService;
import com.hiremate.apply.DocumentRereadService;
import com.hiremate.apply.DocumentTranscript;
import com.hiremate.job.Job;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import com.hiremate.posting.DocumentType;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.function.Predicate;
import java.util.function.Supplier;
import java.util.stream.Stream;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Range;
import org.springframework.data.redis.connection.stream.StreamRecords;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestPropertySource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 서류의 글자를 읽지 못한 지원자를 담당자가 다시 읽게 하는 흐름. AI 워커 대신 작업 스트림에서 작업을 꺼내 보고 결과를 직접 넣는다.
 */
@TestPropertySource(properties = "hiremate.ai.agents.application=remote")
class DocumentRereadTests extends IntegrationTest {

    private static final String ANALYZE = "application/analyze";

    @Autowired
    private ApplicationService applications;

    @Autowired
    private DocumentNormalizationService normalization;

    @Autowired
    private StringRedisTemplate redis;

    @Autowired
    private JdbcTemplate jdbc;

    @Autowired
    private JsonMapper json;

    @Value("${hiremate.jobs.stream}")
    private String jobStream;

    @Value("${hiremate.jobs.result-stream}")
    private String resultStream;

    @Test
    @DisplayName("다시 읽으면 글자가 없는 서류만 보내고, 읽은 글로 본문을 채운 뒤 정제와 분석까지 이어진다")
    void readsOnlyBlankDocumentsAndAnalyzesAgain() throws Exception {
        Applicant applicant = unreadable(false);

        expect(applicant.hr().post(applicant.reread(), null), 202);
        assertThat(applicant.info()).matches(info -> info.analysisStatus() == AnalysisStatus.PENDING
                && !info.unreadable());
        Job reading = awaitJob(DocumentRereadService.JOB, applicant.id());
        assertThat(reading.payload().path("documents")).hasSize(2)
                .allMatch(document -> document.path("pageCount").asInt() == 1
                        && !document.path("content").asString().isEmpty());

        UUID resume = applicant.document(DocumentType.RESUME);
        UUID cover = applicant.document(DocumentType.COVER_LETTER);
        send(reading, new DocumentTranscript(List.of(
                new DocumentTranscript.Document(resume,
                        List.of(new DocumentTranscript.Page(1, "결제 서버를 개발했습니다"))),
                new DocumentTranscript.Document(cover, List.of(new DocumentTranscript.Page(1, " "))))));

        // 읽은 글도 접수한 PDF 글처럼 정제하고, 정제가 끝나야 분석한다
        Job normalize = awaitJob(DocumentNormalizationService.JOB, resume);
        assertThat(normalize.payload().path("pages").get(0).path("text").asString()).isEqualTo("결제 서버를 개발했습니다");
        assertThat(jobs(DocumentNormalizationService.JOB, cover)).isEmpty();
        assertThat(jobs(ANALYZE, applicant.id())).hasSize(1);
        fail(normalize);

        Job analysis = await(() -> jobs(ANALYZE, applicant.id()).stream().skip(1).findFirst().orElse(null));
        assertThat(analysis.payload().path("applicant").path("documents")).extracting(node -> node.path("text")
                .asString()).containsExactly("결제 서버를 개발했습니다", "");
        send(analysis, ApplicationAnalysis.of(5, "한빛카드", List.of()));
        ApplicantInfo done = applicant.await(info -> info.analysisStatus() == AnalysisStatus.DONE);
        assertThat(done.unreadable()).isFalse();
        assertThat(done.careerYears()).isEqualTo(5);
        assertThat(json(expect(applicant.hr().post(applicant.reread(), null), 409)).path("code").asString())
                .isEqualTo("DOCUMENTS_READABLE");
    }

    @Test
    @DisplayName("글자가 있는 서류가 하나라도 있으면 못 읽은 지원자가 아니다")
    void partlyReadableApplicantIsNotUnreadable() throws Exception {
        Applicant applicant = applicant(false, pdf(""), pdf("Collaboration story"));
        fail(awaitJob(DocumentNormalizationService.JOB, applicant.document(DocumentType.COVER_LETTER)));
        send(awaitJob(ANALYZE, applicant.id()), empty());

        assertThat(applicant.await(info -> info.analysisStatus() == AnalysisStatus.DONE).unreadable()).isFalse();
        expect(applicant.hr().post(applicant.reread(), null), 409);
    }

    @Test
    @DisplayName("다시 읽어도 글자가 없으면 분석하지 않고 다시 못 읽은 지원자가 된다")
    void staysUnreadableWhenNothingIsRead() throws Exception {
        Applicant applicant = unreadable(false);
        expect(applicant.hr().post(applicant.reread(), null), 202);

        send(awaitJob(DocumentRereadService.JOB, applicant.id()), new DocumentTranscript(List.of()));

        applicant.await(ApplicantInfo::unreadable);
        assertThat(jobs(ANALYZE, applicant.id())).hasSize(1);
    }

    @Test
    @DisplayName("읽는 작업이 실패하면 분석 중에 멈추지 않고 못 읽은 지원자로 돌아가 다시 누를 수 있고, 앞 작업의 늦은 결과는 버린다")
    void canBeRequestedAgainAfterFailure() throws Exception {
        Applicant applicant = unreadable(false);
        expect(applicant.hr().post(applicant.reread(), null), 202);
        Job first = awaitJob(DocumentRereadService.JOB, applicant.id());
        fail(first);
        applicant.await(ApplicantInfo::unreadable);

        expect(applicant.hr().post(applicant.reread(), null), 202);
        Job second = await(() -> jobs(DocumentRereadService.JOB, applicant.id()).stream().skip(1).findFirst()
                .orElse(null));
        UUID resume = applicant.document(DocumentType.RESUME);
        send(first, transcript(resume, "늦게 온 앞 작업의 글"));
        send(second, transcript(resume, "두 번째로 읽은 글"));

        awaitJob(DocumentNormalizationService.JOB, resume);
        assertThat(applicant.text(DocumentType.RESUME)).isEqualTo("두 번째로 읽은 글");
    }

    @Test
    @DisplayName("동시에 두 번 눌러도 한 번만 읽는다")
    void concurrentRequestsReadOnce() throws Exception {
        Applicant applicant = unreadable(false);
        // 요청마다 세션이 같은 HR로 보낸다
        List<CompletableFuture<Integer>> requests = Stream.generate(() -> CompletableFuture.supplyAsync(() -> {
            try {
                return applicant.hr().post(applicant.reread(), null).statusCode();
            } catch (Exception exception) {
                throw new IllegalStateException(exception);
            }
        })).limit(2).toList();

        assertThat(requests.stream().map(CompletableFuture::join)).containsExactlyInAnyOrder(202, 409);
        awaitJob(DocumentRereadService.JOB, applicant.id());
        assertThat(jobs(DocumentRereadService.JOB, applicant.id())).hasSize(1);
    }

    @Test
    @DisplayName("다른 회사의 지원자, 다른 채용의 경로, 면접관의 요청은 받지 않는다")
    void rejectsRequestsOutsideTheScope() throws Exception {
        Applicant applicant = unreadable(false);
        expect(newHr().post(applicant.reread(), null), 404);
        expect(applicant.hr().post("/api/recruitments/" + UUID.randomUUID() + "/applications/" + applicant.id()
                + "/reading", null), 404);
        expect(newInterviewer(applicant.hr(), "면접관").post(applicant.reread(), null), 403);
        assertThat(applicant.info().unreadable()).isTrue();
    }

    @Test
    @DisplayName("블라인드 채용이면 읽은 글도 학교 이름을 가려 저장하고, 정제에도 가린 글을 보낸다")
    void masksSchoolsInTheTextRead() throws Exception {
        Applicant applicant = unreadable(true);
        expect(applicant.hr().post(applicant.reread(), null), 202);
        UUID resume = applicant.document(DocumentType.RESUME);
        send(awaitJob(DocumentRereadService.JOB, applicant.id()),
                transcript(resume, "한빛대학교를 졸업하고 결제 서버를 개발했습니다"));

        Job normalize = awaitJob(DocumentNormalizationService.JOB, resume);
        assertThat(normalize.payload().path("pages").get(0).path("text").asString())
                .doesNotContain("한빛대학교").contains("결제 서버");
        assertThat(applicant.text(DocumentType.RESUME)).doesNotContain("한빛대학교").contains("결제 서버");
        assertThat(applications.schoolMentioners(applicant.hr().companyId(), applicant.recruitmentId()))
                .containsExactly(applicant.id());
    }

    @Test
    @DisplayName("오래 걸리는 읽기는 기다리고, 작업을 잃었으면 못 읽은 지원자로 돌아간다")
    void recoversOnlyLostReadings() throws Exception {
        Applicant applicant = unreadable(false);
        expect(applicant.hr().post(applicant.reread(), null), 202);
        awaitJob(DocumentRereadService.JOB, applicant.id());
        Instant later = Instant.now().plusSeconds(1);

        normalization.recover(later);
        assertThat(normalization.normalized(applicant.id())).isFalse();

        redis.opsForHash().delete(jobStream + ":open", DocumentRereadService.JOB + ":" + applicant.id());
        normalization.recover(later);
        send(await(() -> jobs(ANALYZE, applicant.id()).stream().skip(1).findFirst().orElse(null)), empty());
        applicant.await(ApplicantInfo::unreadable);
    }

    /** 이력서와 자기소개서에서 글자를 하나도 읽지 못한 채 분석이 끝난 지원자. */
    private Applicant unreadable(boolean blind) throws Exception {
        Applicant applicant = applicant(blind, pdf(""), pdf(""));
        send(awaitJob(ANALYZE, applicant.id()), empty());
        applicant.await(ApplicantInfo::unreadable);
        return applicant;
    }

    private Applicant applicant(boolean blind, byte[] resume, byte[] coverLetter) throws Exception {
        TestApi hr = newHr();
        TestFixtures.Posting posting = blind ? TestFixtures.publishBlind(hr) : TestFixtures.publish(hr, false);
        Map<String, Object> form = TestFixtures.form("reread@example.com", false);
        form.put("resume", new TestApi.FilePart("이력서.pdf", "application/pdf", resume));
        form.put("coverLetter", new TestApi.FilePart("cover.pdf", "application/pdf", coverLetter));
        expect(anonymous().multipart(posting.applyPath(), form), 201);
        UUID recruitmentId = UUID.fromString(posting.recruitmentId());
        return new Applicant(hr, recruitmentId,
                applications.applicants(hr.companyId(), recruitmentId).getFirst().applicationId());
    }

    private static ApplicationAnalysis empty() {
        return new ApplicationAnalysis(null, null, null, List.of(), Map.of());
    }

    private static DocumentTranscript transcript(UUID documentId, String text) {
        return new DocumentTranscript(List.of(new DocumentTranscript.Document(documentId,
                List.of(new DocumentTranscript.Page(1, text)))));
    }

    private Job awaitJob(String type, UUID target) throws InterruptedException {
        return await(() -> jobs(type, target).stream().findFirst().orElse(null));
    }

    private List<Job> jobs(String type, UUID target) {
        return Objects.requireNonNull(redis.opsForStream().range(jobStream, Range.unbounded())).stream()
                .map(record -> json.readValue(String.valueOf(record.getValue().get("job")), Job.class))
                .filter(job -> job.type().equals(type) && job.target().equals(target.toString()))
                .toList();
    }

    private void send(Job job, Object result) {
        finish(job, JobStatus.DONE, json.valueToTree(result), null);
    }

    private void fail(Job job) {
        finish(job, JobStatus.FAILED, null, "모델 오류");
    }

    private void finish(Job job, JobStatus status, JsonNode result, String error) {
        redis.opsForStream().add(StreamRecords.string(Map.of("result", json.writeValueAsString(
                new JobResult(job.jobId(), job.type(), job.target(), status, result, error))))
                .withStreamKey(resultStream));
    }

    private static <T> T await(Supplier<T> found) throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(20));
        while (Instant.now().isBefore(deadline)) {
            T value = found.get();
            if (value != null) {
                return value;
            }
            Thread.sleep(100);
        }
        throw new AssertionError("The expected state was not reached.");
    }

    private final class Applicant {

        private final TestApi hr;
        private final UUID recruitmentId;
        private final UUID id;

        private Applicant(TestApi hr, UUID recruitmentId, UUID id) {
            this.hr = hr;
            this.recruitmentId = recruitmentId;
            this.id = id;
        }

        TestApi hr() {
            return hr;
        }

        UUID recruitmentId() {
            return recruitmentId;
        }

        UUID id() {
            return id;
        }

        String reread() {
            return "/api/recruitments/" + recruitmentId + "/applications/" + id + "/reading";
        }

        ApplicantInfo info() {
            return applications.applicants(hr.companyId(), recruitmentId).getFirst();
        }

        ApplicantInfo await(Predicate<ApplicantInfo> done) throws InterruptedException {
            return DocumentRereadTests.await(() -> done.test(info()) ? info() : null);
        }

        UUID document(DocumentType type) {
            return jdbc.queryForObject("select id from application_documents where application_id = ? and type = ?",
                    UUID.class, id, type.name());
        }

        String text(DocumentType type) {
            return applications.detail(hr.companyId(), id).documents().stream()
                    .filter(document -> document.type() == type).map(ApplicantDocument::text).findFirst().orElseThrow();
        }
    }
}
