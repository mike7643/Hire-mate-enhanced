package com.hiremate.apply;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static com.hiremate.TestFixtures.applicationForm;
import static com.hiremate.TestFixtures.pdf;
import static com.hiremate.TestFixtures.publish;
import static com.hiremate.TestFixtures.publishWithForm;
import static com.hiremate.TestFixtures.question;
import static com.hiremate.TestFixtures.structuredForm;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestApi.FilePart;
import com.hiremate.TestFixtures.Posting;
import com.hiremate.apply.domain.ApplicationReading;
import com.hiremate.apply.domain.ApplicationReadingRepository;
import com.hiremate.posting.DocumentType;
import com.hiremate.posting.PostingService;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 제출 전 파일 읽기와 마감 뒤 늦은 제출. AI는 stub이라 읽기가 바로 끝난다. */
class ApplicationReadingTests extends IntegrationTest {

    private static final String SECRET_LINE = "커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.";
    private static final IntakeReading.FileText PORTFOLIO_TEXT = new IntakeReading.FileText(DocumentType.PORTFOLIO,
            List.of(new IntakeReading.PageText(3, "2023.05 ~ 2023.11 정산 배치 재작성"),
                    new IntakeReading.PageText(4, SECRET_LINE)));

    @Autowired
    private ApplicationReadingService readings;

    @Autowired
    private ApplicationReadingRepository rows;

    @Autowired
    private PostingService postings;

    @Autowired
    private JdbcTemplate jdbc;

    @Autowired
    private JsonMapper json;

    @Autowired
    private StringRedisTemplate redis;

    @Value("${hiremate.jobs.stream}")
    private String stream;

    @Test
    @DisplayName("올린 파일을 읽기 시작하고, 끝나면 칸과 읽은 파일을 보여 준다. 물어볼 점은 주지 않는다")
    void startsReadingAndShowsResult() throws Exception {
        Posting posting = formPosting("OPTIONAL");

        UUID readingId = start(posting, Map.of("resume", resume()));

        JsonNode status = json(expect(anonymous().get(readingsPath(posting) + "/" + readingId), 200));
        assertThat(status.path("status").asString()).isEqualTo("DONE");
        assertThat(status.path("documents").get(0).path("type").asString()).isEqualTo("RESUME");
        assertThat(status.path("documents").get(0).path("pages").asInt()).isEqualTo(1);
        assertThat(status.path("slots").path("careers").isArray()).isTrue();
        assertThat(status.has("doubts")).isFalse();
        assertThat(status.path("submitUntil").isNull()).isTrue();
        Posting other = formPosting("OPTIONAL");
        expect(anonymous().get(readingsPath(other) + "/" + readingId), 404);
    }

    @Test
    @DisplayName("읽는 중에는 워커가 먼저 알린 파일의 칸을 보여 주고, 알린 것이 없으면 비워 둔다")
    void showsCardsOfFilesReadSoFar() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        ApplicationReading reading = rows.save(new ApplicationReading(UUID.fromString(posting.postingId()), "x", 1,
                "y", 2, null, 0, Instant.now()));
        String path = readingsPath(posting) + "/" + reading.getId();

        JsonNode before = json(expect(anonymous().get(path), 200));
        assertThat(before.path("status").asString()).isEqualTo("READING");
        assertThat(before.path("slots").isNull()).isTrue();

        redis.opsForValue().set(stream + ":intake:progress:intake/read:" + reading.getId(), json.writeValueAsString(
                new IntakeReading(List.of(new IntakeReading.ReadDocument(DocumentType.RESUME, 1, true)),
                        IntakeSlots.empty(), List.of(), List.of())));
        JsonNode partial = json(expect(anonymous().get(path), 200));
        assertThat(partial.path("status").asString()).isEqualTo("READING");
        assertThat(partial.path("documents").get(0).path("type").asString()).isEqualTo("RESUME");
        assertThat(partial.path("slots").path("careers").isArray()).isTrue();
    }

    @Test
    @DisplayName("파일을 받지 않는 구성, 구성 없는 공고, 파일 없는 요청은 읽지 않는다")
    void rejectsReadingWhenFilesNotAllowed() throws Exception {
        TestApi hr = newHr();
        Posting none = publishWithForm(hr, applicationForm("NONE", question("q1", "지원 동기", 500)), false);
        Posting legacy = publish(hr, false);
        Posting optional = formPosting("OPTIONAL");

        expect(anonymous().multipart(readingsPath(none), Map.of("resume", resume())), 400);
        expect(anonymous().multipart(readingsPath(legacy), Map.of("resume", resume())), 400);
        expect(anonymous().multipart(readingsPath(optional), Map.of("note", "파일 없음")), 400);
    }

    @Test
    @DisplayName("열 수 없는 파일은 바로 실패로 두고, 글이 없는 스캔본은 AI가 이미지로 읽게 맡긴다")
    void failsBrokenFilesButReadsScans() throws Exception {
        Posting posting = formPosting("OPTIONAL");

        UUID broken = start(posting, Map.of("portfolio", new FilePart("broken.pdf", "application/pdf",
                "not a pdf".getBytes())));
        assertThat(json(expect(anonymous().get(readingsPath(posting) + "/" + broken), 200))
                .path("status").asString()).isEqualTo("FAILED");

        OpenedReading scan = readings.open(UUID.fromString(posting.postingId()),
                new ApplicationForm.Upload("scan.pdf", pdf("")), null, null);
        assertThat(scan.request()).isNotNull();
        assertThat(scan.request().documents()).hasSize(1);
    }

    @Test
    @DisplayName("경험기술서만 올려도 읽고, 쪽 수와 해시를 남긴다")
    void readsAnExperienceStatement() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        ApplicationForm.Upload file = new ApplicationForm.Upload("경험기술서.pdf", pdf("Project A"));

        OpenedReading opened = readings.open(UUID.fromString(posting.postingId()), null, null, file);

        assertThat(opened.request().documents()).extracting(IntakeReadRequest.File::type)
                .containsExactly(DocumentType.EXPERIENCE);
        ApplicationReading saved = rows.findById(opened.readingId()).orElseThrow();
        assertThat(saved.getExperiencePages()).isEqualTo(1);
        assertThat(saved.sameFiles(null, null, ApplicationReadingService.sha256(file))).isTrue();
        assertThat(saved.sameFiles(null, null, null)).isFalse();
    }

    @Test
    @DisplayName("확인 대화 문맥에는 읽기에서 찾은 물어볼 점이 들어가고, 화면 상태에는 들어가지 않는다")
    void contextKeepsDoubtsButStatusHidesThem() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        ApplicationReading reading = rows.save(new ApplicationReading(UUID.fromString(posting.postingId()), "x", 2,
                null, 0, null, 0, Instant.now()));
        readings.complete(reading.getId(), null, new IntakeReading(
                List.of(new IntakeReading.ReadDocument(DocumentType.RESUME, 2, true)), IntakeSlots.empty(),
                List.of(json.readTree("{\"id\":\"d1\",\"kind\":\"PERIOD_MISSING\"}")), List.of()));

        IntakeContext context = readings.context(UUID.fromString(posting.postingId()), reading.getId());

        assertThat(context.doubts()).extracting(doubt -> doubt.path("id").asString()).containsExactly("d1");
        assertThat(context.documents()).extracting(IntakeReading.ReadDocument::pages).containsExactly(2);
        JsonNode status = json(expect(anonymous().get(readingsPath(posting) + "/" + reading.getId()), 200));
        assertThat(status.toString()).doesNotContain("PERIOD_MISSING");
    }

    @Test
    @DisplayName("마감 전에 시작한 읽기가 마감 뒤에 끝났으면 2시간 안에 같은 파일로 늦게 제출할 수 있고, 제출하면 읽기 기록을 지운다")
    void acceptsLateSubmitWithinGrace() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        Instant close = Instant.now().minus(Duration.ofMinutes(10));
        ApplicationReading reading = crossing(posting, close, close.minus(Duration.ofMinutes(5)),
                close.plus(Duration.ofMinutes(3)));
        closeAt(posting, close);

        JsonNode status = json(expect(anonymous().get(readingsPath(posting) + "/" + reading.getId()), 200));
        assertThat(status.path("submitUntil").isNull()).isFalse();
        expect(anonymous().multipart(posting.applyPath(), lateForm("late@example.com", null)), 409);
        expect(anonymous().multipart(posting.applyPath(), lateForm("late@example.com", reading.getId())), 201);

        assertThat(rows.findById(reading.getId())).isEmpty();
    }

    @Test
    @DisplayName("늦은 제출은 2시간이 지났거나, 읽기가 마감 전에 끝났거나 마감 뒤에 시작했거나, 파일이 다르거나, 담당자가 마감했으면 받지 않는다")
    void rejectsLateSubmitOutsideGrace() throws Exception {
        Instant close = Instant.now().minus(Duration.ofMinutes(10));
        Instant before = close.minus(Duration.ofMinutes(5));

        Posting expired = formPosting("OPTIONAL");
        closeAt(expired, close.minus(Duration.ofHours(3)));
        UUID expiredReading = crossing(expired, close.minus(Duration.ofHours(3)),
                close.minus(Duration.ofHours(3)).minusSeconds(60), close.minus(Duration.ofHours(3)).plusSeconds(60))
                .getId();
        Posting early = formPosting("OPTIONAL");
        closeAt(early, close);
        UUID earlyReading = crossing(early, close, before, close.minusSeconds(60)).getId();
        Posting late = formPosting("OPTIONAL");
        closeAt(late, close);
        UUID lateReading = crossing(late, close, close.plusSeconds(10), close.plusSeconds(60)).getId();
        Posting closedByHr = formPosting("OPTIONAL");
        closeAt(closedByHr, close);
        UUID closedReading = crossing(closedByHr, close, before, close.plusSeconds(60)).getId();
        jdbc.update("update job_postings set closed_at = ? where id = ?", Timestamp.from(close.plusSeconds(30)),
                UUID.fromString(closedByHr.postingId()));
        Posting otherFile = formPosting("OPTIONAL");
        closeAt(otherFile, close);
        UUID otherFileReading = crossing(otherFile, close, before, close.plusSeconds(60)).getId();

        expect(anonymous().multipart(expired.applyPath(), lateForm("a@example.com", expiredReading)), 409);
        expect(anonymous().multipart(early.applyPath(), lateForm("b@example.com", earlyReading)), 409);
        expect(anonymous().multipart(late.applyPath(), lateForm("c@example.com", lateReading)), 409);
        expect(anonymous().multipart(closedByHr.applyPath(), lateForm("d@example.com", closedReading)), 409);
        Map<String, Object> changedFile = lateForm("e@example.com", otherFileReading);
        changedFile.put("resume", new FilePart("이력서.pdf", "application/pdf", pdf("Another resume")));
        expect(anonymous().multipart(otherFile.applyPath(), changedFile), 409);
    }

    @Test
    @DisplayName("마감 전에 시작한 읽기가 늦은 제출을 받는 동안에는 자동 마감을 미루고, 끝나면 마감한다")
    void holdsAutoCloseDuringGrace() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        Instant close = Instant.now().minus(Duration.ofMinutes(10));
        UUID postingId = UUID.fromString(posting.postingId());
        crossing(posting, close, close.minus(Duration.ofMinutes(5)), close.plus(Duration.ofMinutes(3)));
        closeAt(posting, close);

        postings.closeExpired(Instant.now());
        assertThat(closedAt(postingId)).isNull();

        postings.closeExpired(Instant.now().plus(Duration.ofHours(3)));
        assertThat(closedAt(postingId)).isNotNull();
    }

    @Test
    @DisplayName("파일 글은 읽기 기록에 남아 확인 대화 문맥에 들어가고, 읽기 상태와 진행 상태에는 나가지 않는다")
    void contextKeepsFileTextsButStatusHidesThem() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        UUID postingId = UUID.fromString(posting.postingId());
        ApplicationReading done = rows.save(new ApplicationReading(postingId, "x", 4, null, 0, null, 0, Instant.now()));
        readings.complete(done.getId(), null, new IntakeReading(
                List.of(new IntakeReading.ReadDocument(DocumentType.PORTFOLIO, 4, true)), IntakeSlots.empty(),
                List.of(), List.of(PORTFOLIO_TEXT)));
        ApplicationReading reading = rows.save(new ApplicationReading(postingId, "x", 4, null, 0, null, 0,
                Instant.now()));
        redis.opsForValue().set(stream + ":intake:progress:intake/read:" + reading.getId(), json.writeValueAsString(
                new IntakeReading(List.of(new IntakeReading.ReadDocument(DocumentType.PORTFOLIO, 4, true)),
                        IntakeSlots.empty(), List.of(), List.of(PORTFOLIO_TEXT))));

        IntakeContext context = readings.context(postingId, done.getId());

        assertThat(context.texts()).containsExactly(PORTFOLIO_TEXT);
        assertThat(rows.findById(done.getId()).orElseThrow().getResult()).contains(SECRET_LINE);
        JsonNode status = json(expect(anonymous().get(readingsPath(posting) + "/" + done.getId()), 200));
        assertThat(status.toString()).doesNotContain(SECRET_LINE).doesNotContain("texts");
        JsonNode progress = json(expect(anonymous().get(readingsPath(posting) + "/" + reading.getId()), 200));
        assertThat(progress.path("status").asString()).isEqualTo("READING");
        assertThat(progress.path("documents").get(0).path("type").asString()).isEqualTo("PORTFOLIO");
        assertThat(progress.toString()).doesNotContain(SECRET_LINE).doesNotContain("texts");
    }

    @Test
    @DisplayName("다른 공고의 읽기 ID로는 파일 글을 꺼낼 수 없다")
    void contextHidesFileTextsOfOtherPosting() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        Posting other = formPosting("OPTIONAL");
        ApplicationReading reading = rows.save(new ApplicationReading(UUID.fromString(posting.postingId()), "x", 4,
                null, 0, null, 0, Instant.now()));
        readings.complete(reading.getId(), null, new IntakeReading(List.of(), IntakeSlots.empty(), List.of(),
                List.of(PORTFOLIO_TEXT)));

        IntakeContext context = readings.context(UUID.fromString(other.postingId()), reading.getId());

        assertThat(context.texts()).isEmpty();
        assertThat(context.documents()).isEmpty();
    }

    @Test
    @DisplayName("파일 글이 생기기 전의 읽기 기록은 파일 글을 빈 목록으로 읽는다")
    void oldResultWithoutTextsReadsEmpty() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        ApplicationReading reading = new ApplicationReading(UUID.fromString(posting.postingId()), "x", 1, null, 0,
                null, 0, Instant.now());
        reading.complete("{\"documents\":[],\"slots\":null,\"doubts\":[{\"id\":\"d1\"}]}", Instant.now());
        rows.save(reading);

        IntakeContext context = readings.context(UUID.fromString(posting.postingId()), reading.getId());

        assertThat(context.texts()).isEmpty();
        assertThat(context.doubts()).hasSize(1);
    }

    @Test
    @DisplayName("시작한 지 6시간이 지난 읽기 기록을 지운다")
    void cleanupDeletesOldReadings() throws Exception {
        Posting posting = formPosting("OPTIONAL");
        ApplicationReading old = rows.save(new ApplicationReading(UUID.fromString(posting.postingId()), null, 0, null,
                0, null, 0, Instant.now().minus(Duration.ofHours(7))));
        ApplicationReading fresh = rows.save(new ApplicationReading(UUID.fromString(posting.postingId()), null, 0,
                null, 0, null, 0, Instant.now()));

        readings.cleanup(Instant.now());

        assertThat(rows.findById(old.getId())).isEmpty();
        assertThat(rows.findById(fresh.getId())).isPresent();
    }

    private Posting formPosting(String files) throws Exception {
        return publishWithForm(newHr(), applicationForm(files, question("q1", "지원 동기", 500)), false);
    }

    private UUID start(Posting posting, Map<String, Object> files) throws Exception {
        return UUID.fromString(json(expect(anonymous().multipart(readingsPath(posting), files), 202))
                .path("readingId").asString());
    }

    /** 이력서(resume())를 올려 started에 시작하고 finished에 끝난 읽기. */
    private ApplicationReading crossing(Posting posting, Instant close, Instant started, Instant finished)
            throws Exception {
        ApplicationReading reading = new ApplicationReading(UUID.fromString(posting.postingId()),
                ApplicationReadingService.sha256(new ApplicationForm.Upload("이력서.pdf", resume().content())), 1,
                null, 0, null, 0, started);
        reading.complete(json.writeValueAsString(new IntakeReading(List.of(), IntakeSlots.empty(), List.of(),
                List.of())),
                finished);
        return rows.save(reading);
    }

    private void closeAt(Posting posting, Instant close) {
        jdbc.update("update job_postings set open_at = ?, close_at = ? where id = ?",
                Timestamp.from(close.minus(Duration.ofDays(3))), Timestamp.from(close),
                UUID.fromString(posting.postingId()));
    }

    private Timestamp closedAt(UUID postingId) {
        return jdbc.queryForObject("select closed_at from job_postings where id = ?", Timestamp.class, postingId);
    }

    private static Map<String, Object> lateForm(String email, UUID readingId) throws Exception {
        Map<String, Object> form = structuredForm(email, new HashMap<>(Map.of("careers", List.of(), "projects",
                List.of(), "education", List.of(), "certificates", List.of(),
                "answers", List.of(Map.of("questionId", "q1", "text", "결제 도메인에서 일하고 싶습니다.")))));
        form.put("resume", resume());
        if (readingId != null) {
            form.put("readingId", readingId.toString());
        }
        return form;
    }

    private static FilePart resume() throws Exception {
        return new FilePart("이력서.pdf", "application/pdf", RESUME);
    }

    private static String readingsPath(Posting posting) {
        return "/api/public/postings/" + posting.postingId() + "/readings";
    }

    private static final byte[] RESUME;

    static {
        try {
            RESUME = pdf("Resume Java Spring");
        } catch (Exception exception) {
            throw new IllegalStateException(exception);
        }
    }
}
