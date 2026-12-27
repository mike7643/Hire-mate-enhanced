package com.hiremate.posting;

import static com.hiremate.TestApi.done;
import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures;
import com.hiremate.TestMailConfiguration;
import com.hiremate.company.AreaLevels;
import com.hiremate.company.AreaWeights;
import com.hiremate.company.Importance;
import com.hiremate.recruit.StageDraft;
import com.hiremate.recruit.StageType;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import tools.jackson.databind.JsonNode;

class PostingTests extends IntegrationTest {

    @Autowired
    private TestMailConfiguration.RecordingMailClient mail;

    @Autowired
    private PostingService postings;

    @Autowired
    private JdbcTemplate jdbc;

    @Test
    @DisplayName("작성 중 공고는 같은 기업만 삭제하며 채용 목록과 개수에서도 사라진다")
    void deletesOnlyOwnDraft() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        expect(newHr().delete(base), 404);
        expect(newInterviewer(hr, "면접관").delete(base), 403);
        expect(anonymous().delete(base), 401);
        expect(hr.get(base), 200);
        expect(hr.delete(base), 204);
        expect(hr.get(base), 404);
        expect(hr.delete(base), 404);
        JsonNode dashboard = json(expect(hr.get("/api/recruitments"), 200));
        assertThat(dashboard.path("items").size()).isZero();
        assertThat(dashboard.path("counts").path("all").asLong()).isZero();
        assertThat(dashboard.path("counts").path("draft").asLong()).isZero();
    }

    @Test
    @DisplayName("게시했거나 진행 중인 공고는 삭제할 수 없다")
    void cannotDeletePublishedRecruitment() throws Exception {
        TestApi hr = newHr();
        TestFixtures.Posting posting = TestFixtures.publish(hr, false);
        String base = "/api/recruitments/" + posting.recruitmentId() + "/posting";
        assertThat(json(expect(hr.delete(base), 409)).path("code").asString()).isEqualTo("RECRUITMENT_LOCKED");
        expect(hr.get(base), 200);
        expect(hr.post(base + "/close", null), 200);
        expect(hr.delete(base), 409);
        expect(hr.get(base), 200);
    }

    @Test
    @DisplayName("이미 지난 접수 시작은 게시한 때로 고치고, 마감이 지났으면 게시하지 않는다")
    void publishMovesPastOpenToNowAndRejectsPastClose() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String draftBase = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, draftBase);
        JsonNode rejected = json(expect(hr.post(draftBase + "/publish", Map.of("openAt",
                now.minus(3, ChronoUnit.DAYS).toString(), "closeAt", now.minus(1, ChronoUnit.HOURS).toString())), 400));
        assertThat(rejected.path("code").asString()).isEqualTo("INVALID_PERIOD");

        // TestFixtures.publish는 접수 시작을 한 시간 전으로 보낸다
        TestFixtures.Posting posting = TestFixtures.publish(hr, false);
        JsonNode published = json(expect(hr.get("/api/recruitments/" + posting.recruitmentId() + "/posting"), 200));
        assertThat(Instant.parse(published.path("openAt").asString())).isAfterOrEqualTo(now);
    }

    @Test
    @DisplayName("종료된 공고는 목록과 조회에서 제거하되 연결된 공고와 전형 기록을 보존한다")
    void archivesClosedRecruitment() throws Exception {
        TestApi hr = newHr();
        TestFixtures.Posting posting = TestFixtures.publish(hr, false);
        String base = "/api/recruitments/" + posting.recruitmentId() + "/posting";
        JsonNode progress = json(expect(hr.post(base + "/close", null), 200));
        for (JsonNode stage : progress.path("stages")) {
            String stagePath = "/api/stages/" + stage.path("id").asString();
            expect(hr.post(stagePath + "/confirm", null), 200);
            expect(hr.post(stagePath + "/finish", null), 200);
        }
        assertThat(json(expect(hr.get(base), 200)).path("status").asString()).isEqualTo("CLOSED");
        expect(newHr().delete(base), 404);
        expect(hr.delete(base), 204);
        expect(hr.get(base), 404);
        expect(hr.delete(base), 404);
        expect(anonymous().get("/api/public/postings/" + posting.postingId()), 404);
        JsonNode dashboard = json(expect(hr.get("/api/recruitments"), 200));
        assertThat(dashboard.path("items").size()).isZero();
        assertThat(dashboard.path("counts").path("closed").asLong()).isZero();
        UUID id = UUID.fromString(posting.recruitmentId());
        assertThat(jdbc.queryForObject("select count(*) from job_postings where recruitment_id = ?",
                Long.class, id)).isEqualTo(1L);
        assertThat(jdbc.queryForObject("select count(*) from stages where recruitment_id = ?",
                Long.class, id)).isEqualTo(2L);
    }

    @Test
    @DisplayName("새 채용은 설정의 회사 소개 · 복지 · 회사 주소 · 필수 안내 문구로 공고 초안을 연다")
    void newRecruitmentStartsFromCompanyTemplate() throws Exception {
        TestApi hr = newHr();
        expect(hr.put("/api/companies/me/profile", Map.of("intro", "핀테크 기업이에요.", "culture", "",
                "talents", List.of(), "benefits", List.of("유연 근무"), "address", "서울 강남구 테헤란로 123")), 200);
        expect(hr.put("/api/companies/me/posting-settings",
                Map.of("writingStyle", "", "requiredNotices", List.of("채용 일정은 바뀔 수 있어요."))), 200);

        JsonNode posting = json(expect(hr.post("/api/recruitments", null), 201));

        assertThat(posting.path("status").asString()).isEqualTo("DRAFT");
        assertThat(posting.path("content").path("intro").asString()).isEqualTo("핀테크 기업이에요.");
        assertThat(posting.path("content").path("location").asString()).isEqualTo("서울 강남구 테헤란로 123");
        assertThat(posting.path("content").path("benefits").get(0).asString()).isEqualTo("유연 근무");
        assertThat(posting.path("notices").get(0).asString()).isEqualTo("채용 일정은 바뀔 수 있어요.");
        assertThat(posting.path("stages").get(0).path("type").asString()).isEqualTo("DOCUMENT");
        assertThat(posting.path("documents").get(2).path("required").asBoolean()).isFalse();
    }

    @Test
    @DisplayName("AI 수정안은 적용해야 공고에 반영되고, 전형 절차는 말한 순서와 종류로 정리된다")
    void aiSuggestionChangesPostingOnlyAfterApply() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";

        JsonNode answer = done(expect(hr.post(base + "/ai-requests",
                Map.of("message", "전형은 서류, 코딩테스트, 1차 면접, 임원 면접 순으로 해줘.")), 200));
        assertThat(answer.path("reply").asString()).contains("평가 1개", "면접 2개");
        assertThat(answer.path("stub").asBoolean()).isTrue();
        assertThat(answer.path("ncsSources").isArray()).isTrue();
        assertThat(answer.path("ncsSources").size()).isZero();
        JsonNode suggestion = answer.path("posting").path("suggestion");
        assertThat(suggestion.path("stages").size()).isEqualTo(4);
        assertThat(suggestion.path("stages").get(1).path("type").asString()).isEqualTo("ASSESSMENT");
        assertThat(answer.path("posting").path("stages").size()).isEqualTo(3);

        JsonNode applied = json(expect(hr.post(base + "/suggestion/apply", null), 200));
        assertThat(applied.path("stages").get(0).path("name").asString()).isEqualTo("서류 전형");
        assertThat(applied.path("stages").get(3).path("name").asString()).isEqualTo("임원 면접");
        assertThat(applied.path("suggestion").isNull()).isTrue();

        JsonNode unclear = done(expect(hr.post(base + "/ai-requests",
                Map.of("message", "전형은 서류, 컬처핏, 면접 순으로 해줘.")), 200));
        assertThat(unclear.path("reply").asString()).contains("컬처핏");
        assertThat(unclear.path("posting").path("suggestion").isNull()).isTrue();

        expect(hr.post(base + "/ai-requests", Map.of("message", "포트폴리오도 필수로 받아줘.")), 200);
        JsonNode withPortfolio = json(expect(hr.post(base + "/suggestion/apply", null), 200));
        assertThat(withPortfolio.path("documents").get(2).path("required").asBoolean()).isTrue();

        expect(hr.post(base + "/ai-requests", Map.of("message", "우대 사항에 결제·정산 경험을 더 구체적으로 써줘")), 200);
        JsonNode discarded = json(expect(hr.post(base + "/suggestion/discard", null), 200));
        assertThat(discarded.path("content").path("preferred").size()).isZero();
    }

    @Test
    @DisplayName("수정안은 칸마다 적용하거나 되돌릴 수 있고, 남은 칸은 수정안으로 남는다")
    void suggestionIsResolvedPerField() throws Exception {
        TestApi hr = newHr();
        UUID id = UUID.fromString(json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId")
                .asString());
        String base = "/api/recruitments/" + id + "/posting";
        PostingContent before = postings.draftContext(hr.companyId(), id).content();
        PostingContent suggested = new PostingContent("결제 백엔드 개발자", before.jobCategory(),
                before.employmentType(), before.career(), before.location(), before.intro(), List.of("결제 API 개발"),
                List.of("Java 서버 개발 경력 3년 이상"), List.of("정산 시스템 경험"), before.benefits());
        postings.suggest(hr.companyId(), id, new PostingSuggestion(suggested,
                List.of(new StageDraft("서류 전형", StageType.DOCUMENT), new StageDraft("1차 면접", StageType.INTERVIEW)),
                null, List.of("title", "duties", "qualifications", "preferred", "stages")));

        JsonNode applied = json(expect(hr.post(base + "/suggestion/apply",
                Map.of("fields", List.of("preferred", "stages"))), 200));
        assertThat(applied.path("content").path("preferred").get(0).asString()).isEqualTo("정산 시스템 경험");
        assertThat(applied.path("content").path("qualifications").size()).isZero();
        assertThat(applied.path("stages").size()).isEqualTo(2);
        assertThat(applied.path("suggestion").path("changedFields").toString())
                .isEqualTo("[\"title\",\"duties\",\"qualifications\"]");
        assertThat(applied.path("suggestion").path("stages").isNull()).isTrue();

        JsonNode discarded = json(expect(hr.post(base + "/suggestion/discard",
                Map.of("fields", List.of("qualifications"))), 200));
        assertThat(discarded.path("suggestion").path("changedFields").toString()).isEqualTo("[\"title\",\"duties\"]");
        assertThat(discarded.path("content").path("qualifications").size()).isZero();
        expect(hr.post(base + "/suggestion/apply", Map.of("fields", List.of("benefits"))), 400);

        JsonNode rest = json(expect(hr.post(base + "/suggestion/apply", null), 200));
        assertThat(rest.path("content").path("title").asString()).isEqualTo("결제 백엔드 개발자");
        assertThat(rest.path("content").path("duties").get(0).asString()).isEqualTo("결제 API 개발");
        assertThat(rest.path("content").path("preferred").get(0).asString()).isEqualTo("정산 시스템 경험");
        assertThat(rest.path("suggestion").isNull()).isTrue();
    }

    @Test
    @DisplayName("모집 조건(채용 인원 · 직급 · 학력 · 근무 일시 · 급여)을 저장하고 AI 수정안으로 고치며, 지원자 화면에 보여 준다. "
            + "고용 형태와 경력은 정해 둔 값만 받는다")
    void recruitmentConditionsAreSavedAndShown() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        UUID id = UUID.fromString(draft.path("recruitmentId").asString());
        String base = "/api/recruitments/" + id + "/posting";
        assertThat(draft.path("content").path("headcount").isNull()).isTrue();
        // 회사 소개에 없는 근무 조건은 예시 값으로 채워 둔다
        assertThat(draft.path("content").path("salary").asString()).isEqualTo("회사 내규에 따름");
        assertThat(draft.path("content").path("workHours").asString()).isEqualTo("주 5일(월~금) 10:00~19:00");

        Map<String, Object> content = new HashMap<>(Map.of("title", "결제 백엔드 개발자", "jobCategory", "",
                "employmentType", "", "career", "", "location", "", "intro", "", "duties", List.of(),
                "qualifications", List.of(), "preferred", List.of(), "benefits", List.of()));
        content.putAll(Map.of("headcount", 3, "position", " 사원~대리 ", "education", "학력 무관",
                "workHours", "주 5일(월~금) 10:00~19:00", "salary", "회사 내규에 따름"));
        JsonNode saved = json(expect(hr.put(base, content), 200)).path("content");
        assertThat(saved.path("headcount").asInt()).isEqualTo(3);
        assertThat(saved.path("position").asString()).isEqualTo("사원~대리");
        content.put("headcount", 0);
        expect(hr.put(base, content), 400);
        content.put("headcount", 3);
        content.put("employmentType", "비정규직");
        expect(hr.put(base, content), 400);
        content.put("employmentType", "파견직");
        assertThat(json(expect(hr.put(base, content), 200)).path("content").path("employmentType").asString())
                .isEqualTo("파견직");
        content.put("career", "3년 차 이상");
        expect(hr.put(base, content), 400);
        content.put("career", "경력 3년 이상");
        assertThat(json(expect(hr.put(base, content), 200)).path("content").path("career").asString())
                .isEqualTo("경력 3년 이상");

        PostingContent current = postings.draftContext(hr.companyId(), id).content();
        PostingContent suggested = new PostingContent(current.title(), current.jobCategory(),
                current.employmentType(), current.career(), current.location(), current.intro(), current.duties(),
                current.qualifications(), current.preferred(), current.benefits(), 5, current.position(),
                current.education(), current.workHours(), current.salary());
        postings.suggest(hr.companyId(), id, new PostingSuggestion(suggested, null, null, List.of("headcount")));
        JsonNode applied = json(expect(hr.post(base + "/suggestion/apply", null), 200)).path("content");
        assertThat(applied.path("headcount").asInt()).isEqualTo(5);
        assertThat(applied.path("salary").asString()).isEqualTo("회사 내규에 따름");

        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);
        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + draft.path("postingId").asString()),
                200)).path("content");
        assertThat(careers.path("headcount").asInt()).isEqualTo(5);
        assertThat(careers.path("workHours").asString()).isEqualTo("주 5일(월~금) 10:00~19:00");
    }

    @Test
    @DisplayName("블라인드 채용은 학력 칸을 비우고, 학력 · 출신 학교 조건이 있으면 게시하지 않으며, 채용 페이지에 알린다")
    void blindPostingHidesEducationConditions() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String id = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = new HashMap<>(Map.of("title", "백엔드 개발자", "jobCategory", "개발",
                "employmentType", "정규직", "career", "신입", "location", "서울", "intro", "",
                "duties", List.of("결제 개발"), "qualifications", List.of("Java 기초 지식", "4년제 대학교 졸업자"),
                "preferred", List.of("컴퓨터공학 전공"), "benefits", List.of()));
        content.put("education", "대졸 이상");
        assertThat(json(expect(hr.put(base, content), 200)).path("content").path("blind").asBoolean()).isFalse();

        content.put("blind", true);
        JsonNode blind = json(expect(hr.put(base, content), 200));
        assertThat(blind.path("content").path("blind").asBoolean()).isTrue();
        assertThat(blind.path("content").path("education").asString()).isEmpty();
        // 블라인드 여부를 빼고 보내면 그대로 둔다
        content.remove("blind");
        assertThat(json(expect(hr.put(base, content), 200)).path("content").path("blind").asBoolean()).isTrue();

        Instant now = Instant.now();
        Map<String, Object> period = Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString());
        TestFixtures.confirmCriteria(hr, base);
        assertThat(json(expect(hr.post(base + "/publish", period), 409)).path("code").asString())
                .isEqualTo("BLIND_CONDITION");

        // 직무와 관련된 전공은 블라인드여도 쓸 수 있다
        content.put("qualifications", List.of("Java 기초 지식"));
        expect(hr.put(base, content), 200);
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", period), 200);
        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + draft.path("postingId").asString()),
                200));
        assertThat(careers.path("content").path("blind").asBoolean()).isTrue();
        assertThat(careers.path("content").path("preferred").get(0).asString()).isEqualTo("컴퓨터공학 전공");
    }

    @Test
    @DisplayName("서류 필수 조건은 공고에 있는 줄만 저장하고, 줄이 빠지거나 AI 수정안으로 바뀌면 표시도 빠지며, 지원자에게는 보내지 않는다")
    void requiredCriteriaFollowLinesAndStayHidden() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        UUID id = UUID.fromString(draft.path("recruitmentId").asString());
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = new HashMap<>(Map.of("title", "결제 백엔드 개발자", "jobCategory", "",
                "employmentType", "", "career", "", "location", "", "intro", "", "duties", List.of("결제 개발"),
                "qualifications", List.of("Java 3년 이상", "학사 이상"), "preferred", List.of("금융 도메인 경험"),
                "benefits", List.of()));
        content.put("requiredQualifications", List.of("Java 3년 이상", "공고에 없는 줄"));
        content.put("requiredPreferred", List.of("금융 도메인 경험"));
        JsonNode required = json(expect(hr.put(base, content), 200)).path("required");
        assertThat(required.path("qualifications")).extracting(JsonNode::asString).containsExactly("Java 3년 이상");
        assertThat(required.path("preferred")).extracting(JsonNode::asString).containsExactly("금융 도메인 경험");

        // 표시를 빼고 보내면 그대로 두고, 본문에서 빠진 줄의 표시만 뺀다
        content.remove("requiredQualifications");
        content.remove("requiredPreferred");
        content.put("preferred", List.of("대용량 트래픽 경험"));
        required = json(expect(hr.put(base, content), 200)).path("required");
        assertThat(required.path("qualifications")).extracting(JsonNode::asString).containsExactly("Java 3년 이상");
        assertThat(required.path("preferred")).isEmpty();

        // AI 수정안으로 그 줄이 바뀌면 표시가 빠진다
        PostingContent current = postings.draftContext(hr.companyId(), id).content();
        PostingContent suggested = new PostingContent(current.title(), current.jobCategory(),
                current.employmentType(), current.career(), current.location(), current.intro(), current.duties(),
                List.of("Java · Spring 3년 이상", "학사 이상"), current.preferred(), current.benefits(),
                current.headcount(), current.position(), current.education(), current.workHours(), current.salary());
        postings.suggest(hr.companyId(), id, new PostingSuggestion(suggested, null, null, List.of("qualifications")));
        assertThat(json(expect(hr.post(base + "/suggestion/apply", null), 200)).path("required")
                .path("qualifications")).isEmpty();

        content.put("qualifications", List.of("Java · Spring 3년 이상", "학사 이상"));
        content.put("requiredQualifications", List.of("학사 이상"));
        content.put("requiredPreferred", List.of());
        expect(hr.put(base, content), 200);
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);
        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + draft.path("postingId").asString()),
                200));
        assertThat(careers.has("required")).isFalse();
        assertThat(careers.path("content").has("requiredQualifications")).isFalse();
        assertThat(json(expect(hr.get(base), 200)).path("required").path("qualifications"))
                .extracting(JsonNode::asString).containsExactly("학사 이상");
    }

    @Test
    @DisplayName("줄 중요도는 공고에 있는 줄에만 남고, 필수 자격요건에는 두지 않으며, 우대사항 높음은 필수 표시로도 저장한다")
    void importanceFollowsLines() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        UUID id = UUID.fromString(draft.path("recruitmentId").asString());
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = weighted(List.of("Java 3년 이상", "대용량 처리", "SQL"),
                List.of("Kafka 운영", "오픈소스 기여"));
        content.put("requiredQualifications", List.of("Java 3년 이상"));
        content.put("evaluation", Map.of(
                "qualifications", marks(List.of(" 대용량 처리 ", "Java 3년 이상", "공고에 없는 줄"), List.of("SQL")),
                "preferred", marks(List.of("Kafka 운영"), List.of("오픈소스 기여"))));

        JsonNode saved = json(expect(hr.put(base, content), 200));
        assertMarks(saved.path("evaluation").path("qualifications"), List.of("대용량 처리"), List.of("SQL"));
        assertMarks(saved.path("evaluation").path("preferred"), List.of("Kafka 운영"), List.of("오픈소스 기여"));
        assertThat(saved.path("required").path("preferred")).extracting(JsonNode::asString)
                .containsExactly("Kafka 운영");

        // 빼고 보내면 그대로 두고, 본문에서 빠진 줄의 중요도만 뺀다
        content.remove("evaluation");
        content.remove("requiredQualifications");
        content.put("preferred", List.of("오픈소스 기여"));
        saved = json(expect(hr.put(base, content), 200));
        assertMarks(saved.path("evaluation").path("qualifications"), List.of("대용량 처리"), List.of("SQL"));
        assertMarks(saved.path("evaluation").path("preferred"), List.of(), List.of("오픈소스 기여"));
        assertThat(saved.path("required").path("preferred")).isEmpty();

        // 필수로 켠 줄의 중요도는 지운다. 우대사항 필수만 보내는 요청은 높음으로 읽는다
        content.put("requiredQualifications", List.of("Java 3년 이상", "대용량 처리"));
        content.put("requiredPreferred", List.of("오픈소스 기여"));
        saved = json(expect(hr.put(base, content), 200));
        assertMarks(saved.path("evaluation").path("qualifications"), List.of(), List.of("SQL"));
        assertMarks(saved.path("evaluation").path("preferred"), List.of("오픈소스 기여"), List.of());

        // AI 수정안으로 바뀐 줄은 보통으로 돌아간다
        PostingContent current = postings.draftContext(hr.companyId(), id).content();
        PostingContent suggested = new PostingContent(current.title(), current.jobCategory(),
                current.employmentType(), current.career(), current.location(), current.intro(), current.duties(),
                List.of("Java 3년 이상", "대용량 처리", "SQL 튜닝"), current.preferred(), current.benefits(),
                current.headcount(), current.position(), current.education(), current.workHours(), current.salary());
        postings.suggest(hr.companyId(), id, new PostingSuggestion(suggested, null, null, List.of("qualifications")));
        saved = json(expect(hr.post(base + "/suggestion/apply", null), 200));
        assertMarks(saved.path("evaluation").path("qualifications"), List.of(), List.of());
    }

    @Test
    @DisplayName("비중을 정하지 않은 초안은 회사 설정을 따르고, 게시하면 비중과 인재상 중요도까지 고정되어 지원자에게는 보내지 않는다")
    void publishFreezesEvaluation() throws Exception {
        TestApi hr = newHr();
        String settings = "/api/companies/me/evaluation-settings";
        expect(hr.put("/api/companies/me/profile", Map.of("intro", "", "culture", "", "talents",
                List.of(Map.of("title", "협업", "description", "")), "benefits", List.of())), 200);
        expect(hr.put(settings, Map.of("levels", levels("NORMAL", "HIGH", "LOW"), "talents",
                List.of(Map.of("title", "협업", "importance", "HIGH")))), 200);
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        UUID id = UUID.fromString(draft.path("recruitmentId").asString());
        String base = "/api/recruitments/" + id + "/posting";
        assertThat(draft.path("evaluation").path("levels").isNull()).isTrue();
        assertLevels(draft.path("evaluation").path("companyLevels"), "NORMAL", "HIGH", "LOW");
        assertThat(postings.evaluation(hr.companyId(), id)).isEmpty();

        Map<String, Object> content = weighted(List.of("Java 3년 이상"), List.of("Kafka 운영"));
        content.put("evaluation", Map.of("levels", Map.of("qualification", "HIGH", "preference", "LOW")));
        assertThat(json(expect(hr.put(base, content), 400)).path("code").asString()).isEqualTo("INVALID_INPUT");
        content.put("evaluation", Map.of("levels", levels("HIGH", "LOW", "HIGHEST")));
        assertThat(json(expect(hr.put(base, content), 400)).path("code").asString()).isEqualTo("INVALID_INPUT");
        content.put("evaluation", Map.of("levels", levels("HIGH", "LOW", "LOW")));
        assertLevels(json(expect(hr.put(base, content), 200)).path("evaluation").path("levels"), "HIGH", "LOW", "LOW");
        // 비중을 빼고 보내면 회사 설정을 다시 따른다
        content.put("evaluation", Map.of("preferred", marks(List.of("Kafka 운영"), List.of())));
        assertThat(json(expect(hr.put(base, content), 200)).path("evaluation").path("levels").isNull()).isTrue();

        publish(hr, base);
        expect(hr.put(settings, Map.of("levels", levels("LOW", "LOW", "HIGH"), "talents",
                List.of(Map.of("title", "협업", "importance", "LOW")))), 200);

        JsonNode published = json(expect(hr.get(base), 200)).path("evaluation");
        assertLevels(published.path("levels"), "NORMAL", "HIGH", "LOW");
        assertThat(published.path("areas").isNull()).isTrue();
        PostingEvaluation frozen = postings.evaluation(hr.companyId(), id).orElseThrow();
        assertThat(frozen.levels()).isEqualTo(new AreaLevels(Importance.NORMAL, Importance.HIGH, Importance.LOW));
        assertThat(frozen.preferred().high()).containsExactly("Kafka 운영");
        assertThat(frozen.talents().high()).containsExactly("협업");
        expect(hr.put(base, content), 409);
        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + draft.path("postingId").asString()),
                200));
        assertThat(careers.toString()).doesNotContain("evaluation", "companyLevels", "\"high\"");
    }

    @Test
    @DisplayName("이 공고만 따로 정한 비중은 회사 설정이 달라도 그대로 고정된다")
    void publishFreezesOwnLevels() throws Exception {
        TestApi hr = newHr();
        UUID id = UUID.fromString(json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId")
                .asString());
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = weighted(List.of("Java 3년 이상"), List.of("Kafka 운영"));
        content.put("evaluation", Map.of("levels", levels("LOW", "HIGH", "HIGH")));
        expect(hr.put(base, content), 200);
        publish(hr, base);

        assertThat(postings.evaluation(hr.companyId(), id).orElseThrow().levels())
                .isEqualTo(new AreaLevels(Importance.LOW, Importance.HIGH, Importance.HIGH));
    }

    @Test
    @DisplayName("퍼센트로 게시한 예전 공고는 고정한 퍼센트를 그대로 읽는다")
    void publishedPercentsStayAsTheyWere() throws Exception {
        TestApi hr = newHr();
        UUID id = UUID.fromString(json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId")
                .asString());
        String base = "/api/recruitments/" + id + "/posting";
        expect(hr.put(base, weighted(List.of("Java 3년 이상"), List.of("Kafka 운영"))), 200);
        publish(hr, base);
        TestFixtures.publishedWithPercents(jdbc, id, 45, 35, 20);

        JsonNode evaluation = json(expect(hr.get(base), 200)).path("evaluation");
        assertThat(evaluation.path("levels").isNull()).isTrue();
        assertThat(List.of(evaluation.path("areas").path("qualification").asInt(),
                evaluation.path("areas").path("preference").asInt(), evaluation.path("areas").path("talent").asInt()))
                .containsExactly(45, 35, 20);
        assertThat(postings.evaluation(hr.companyId(), id).orElseThrow().weights())
                .isEqualTo(new AreaWeights(45, 35, 20));
    }

    @Test
    @DisplayName("중요도가 생기기 전에 우대사항을 필수로 표시한 초안은 높음으로 읽고, 그때 게시한 공고에는 값이 없다")
    void oldRequiredPreferredReadsAsHigh() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = weighted(List.of("Java 3년 이상"), List.of("Kafka 운영"));
        content.put("requiredPreferred", List.of("Kafka 운영"));
        expect(hr.put(base, content), 200);
        clearEvaluation(id);

        assertMarks(json(expect(hr.get(base), 200)).path("evaluation").path("preferred"), List.of("Kafka 운영"),
                List.of());
        publish(hr, base);
        assertThat(postings.evaluation(hr.companyId(), UUID.fromString(id)).orElseThrow().preferred().high())
                .containsExactly("Kafka 운영");

        clearEvaluation(id);
        assertThat(json(expect(hr.get(base), 200)).path("evaluation").isNull()).isTrue();
        assertThat(postings.evaluation(hr.companyId(), UUID.fromString(id))).isEmpty();
    }

    @Test
    @DisplayName("비중과 자격요건 중요도가 달라도 평가 기준 버전은 같아 분석을 다시 하지 않는다")
    void rubricVersionIgnoresWeights() throws Exception {
        TestApi hr = newHr();
        UUID id = UUID.fromString(json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId")
                .asString());
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = weighted(List.of("Java 3년 이상"), List.of("Kafka 운영"));
        expect(hr.put(base, content), 200);
        String before = postings.screeningRubric(hr.companyId(), id).criteriaVersion();
        content.put("evaluation", Map.of("levels", levels("LOW", "HIGH", "LOW"), "qualifications",
                marks(List.of("Java 3년 이상"), List.of()), "preferred", marks(List.of(), List.of("Kafka 운영"))));
        expect(hr.put(base, content), 200);
        assertThat(postings.screeningRubric(hr.companyId(), id).criteriaVersion()).isEqualTo(before);
    }

    private void clearEvaluation(String recruitmentId) {
        jdbc.update("update job_postings set evaluation_weights = null where recruitment_id = ?",
                UUID.fromString(recruitmentId));
    }

    private static Map<String, Object> weighted(List<String> qualifications, List<String> preferred) {
        return new HashMap<>(Map.of("title", "결제 백엔드 개발자", "jobCategory", "", "employmentType", "", "career", "",
                "location", "", "intro", "", "duties", List.of("결제 개발"), "qualifications", qualifications,
                "preferred", preferred, "benefits", List.of()));
    }

    private static Map<String, Object> levels(String qualification, String preference, String talent) {
        return Map.of("qualification", qualification, "preference", preference, "talent", talent);
    }

    private static Map<String, Object> marks(List<String> high, List<String> low) {
        return Map.of("high", high, "low", low);
    }

    private static void publish(TestApi hr, String base) throws Exception {
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);
    }

    private static void assertMarks(JsonNode marks, List<String> high, List<String> low) {
        assertThat(marks.path("high")).extracting(JsonNode::asString).containsExactlyElementsOf(high);
        assertThat(marks.path("low")).extracting(JsonNode::asString).containsExactlyElementsOf(low);
    }

    private static void assertLevels(JsonNode levels, String qualification, String preference, String talent) {
        assertThat(List.of(levels.path("qualification").asString(), levels.path("preference").asString(),
                levels.path("talent").asString())).containsExactly(qualification, preference, talent);
    }

    @Test
    @DisplayName("HR이 전형 절차를 직접 정하면 그 순서와 종류로 저장하고 안내는 이름으로 이어 받으며, 게시하면 잠긴다")
    void hrEditsStagesDirectly() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String id = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        JsonNode saved = json(expect(hr.put(base + "/stages", Map.of("stages", List.of(
                stage(" 서류 전형 ", "DOCUMENT"), stage("코딩테스트", "ASSESSMENT"), stage("1차 면접", "INTERVIEW")))), 200));
        assertThat(saved.path("stages").get(0).path("name").asString()).isEqualTo("서류 전형");
        assertThat(saved.path("stages").get(1).path("type").asString()).isEqualTo("ASSESSMENT");
        String coding = saved.path("stages").get(1).path("id").asString();
        // 면접이 아닌 전형은 시작 시각을 받고, 면접은 지원자마다 시간을 배정해 시각을 버린다
        JsonNode codingGuide = json(expect(hr.put("/api/stages/" + coding + "/guide", Map.of("schedule", day(5),
                "time", "14:00", "method", "ONLINE", "place", "", "preparation", "", "note", "")), 200));
        assertThat(codingGuide.path("type").asString()).isEqualTo("ASSESSMENT");
        assertThat(codingGuide.path("guide").path("time").asString()).isEqualTo("14:00:00");
        // 오늘로 정한 시작 시각이 이미 지났으면 저장하지 않는다
        String today = LocalDate.now(ZoneId.of("Asia/Seoul")).toString();
        assertThat(json(expect(hr.put("/api/stages/" + coding + "/guide", Map.of("schedule", today, "time", "00:00",
                "method", "ONLINE", "place", "", "preparation", "", "note", "")), 400)).path("code").asString())
                .isEqualTo("GUIDE_DATE_PAST");
        String interview = saved.path("stages").get(2).path("id").asString();
        assertThat(json(expect(hr.put("/api/stages/" + interview + "/guide", Map.of("schedule", day(9),
                "time", "10:00", "place", "", "preparation", "", "note", "")), 200)).path("guide").path("time")
                .isNull()).isTrue();

        JsonNode moved = json(expect(hr.put(base + "/stages", Map.of("stages", List.of(stage("서류 전형", "DOCUMENT"),
                stage("1차 면접", "INTERVIEW"), stage("코딩테스트", "ASSESSMENT")))), 200));
        assertThat(moved.path("stages").get(2).path("name").asString()).isEqualTo("코딩테스트");
        JsonNode guides = json(expect(hr.get("/api/recruitments/" + id + "/stage-guides"), 200));
        assertThat(guides.get(1).path("name").asString()).isEqualTo("코딩테스트");
        assertThat(guides.get(1).path("guide").path("schedule").asString()).isEqualTo(day(5));

        assertThat(json(expect(hr.put(base + "/stages", Map.of("stages", List.of(stage("면접", "INTERVIEW"),
                stage("면접", "INTERVIEW")))), 400)).path("code").asString()).isEqualTo("DUPLICATE_STAGE_NAME");
        expect(hr.put(base + "/stages", Map.of("stages", List.of())), 400);
        expect(hr.put(base + "/stages", Map.of("stages", List.of(stage(" ", "DOCUMENT")))), 400);
        expect(newHr().put(base + "/stages", Map.of("stages", List.of(stage("서류", "DOCUMENT")))), 404);

        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);
        expect(hr.put(base + "/stages", Map.of("stages", List.of(stage("서류 전형", "DOCUMENT")))), 409);
    }

    @Test
    @DisplayName("게시한 공고는 본문과 수정안을 바꿀 수 없고 AI 요청에는 바로 안내하며, 전형별 안내만 고칠 수 있다")
    void publishedPostingIsLocked() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = Map.of("title", "결제 백엔드 개발자", "jobCategory", "", "employmentType", "",
                "career", "", "location", "", "intro", "", "duties", List.of(), "qualifications", List.of("SQL 경험"),
                "preferred", List.of(), "benefits", List.of());
        expect(hr.put(base, content), 200);
        expect(hr.put(base + "/stages", Map.of("stages", List.of(stage("서류 전형", "DOCUMENT"),
                stage("1차 면접", "INTERVIEW")))), 200);
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);

        assertThat(json(expect(hr.put(base, content), 409)).path("code").asString()).isEqualTo("RECRUITMENT_LOCKED");
        JsonNode answer = done(expect(hr.post(base + "/ai-requests", Map.of("message", "우대 사항 써 줘")), 200));
        assertThat(answer.path("reply").asString()).startsWith("게시한 공고는 바꿀 수 없어요.");
        assertThat(answer.path("posting").path("suggestion").isNull()).isTrue();
        String guide = "/api/stages/" + json(expect(hr.get("/api/recruitments/" + id + "/stage-guides"), 200))
                .get(0).path("stageId").asString() + "/guide";
        expect(hr.put(guide, Map.of("schedule", day(12), "method", "OFFLINE", "place", "본사 5층",
                "preparation", "", "note", "")), 200);
    }

    @Test
    @DisplayName("HR이 고른 줄만 AI에게 맡기고, 공고에 없는 줄을 고르면 다시 고르게 한다")
    void aiRevisesOnlyTheChosenLine() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        expect(hr.put(base, Map.of("title", "결제 백엔드 개발자", "jobCategory", "", "employmentType", "",
                "career", "", "location", "", "intro", "", "duties", List.of(), "qualifications", List.of(),
                "preferred", List.of("금융 도메인 경험", "대용량 트래픽 처리 경험"), "benefits", List.of())), 200);

        JsonNode answer = done(expect(hr.post(base + "/ai-requests", Map.of("message", "이 줄 지워 줘",
                "focus", Map.of("field", "preferred", "index", 0))), 200));
        JsonNode suggestion = answer.path("posting").path("suggestion");
        assertThat(suggestion.path("changedFields").toString()).isEqualTo("[\"preferred\"]");
        assertThat(suggestion.path("content").path("preferred").toString()).isEqualTo("[\"대용량 트래픽 처리 경험\"]");

        JsonNode missing = done(expect(hr.post(base + "/ai-requests", Map.of("message", "고쳐 줘",
                "focus", Map.of("field", "preferred", "index", 2))), 200));
        assertThat(missing.path("reply").asString()).startsWith("고른 줄을 공고에서 찾지 못했어요.");
        expect(hr.post(base + "/ai-requests", Map.of("message", "고쳐 줘",
                "focus", Map.of("field", "title", "index", 0))), 400);
        expect(hr.post(base + "/ai-requests", Map.of("message", "고쳐 줘",
                "focus", Map.of("field", "preferred", "index", -1))), 400);
    }

    @Test
    @DisplayName("전형별 안내는 날짜 형식 · 지난 날짜 · 앞뒤 전형 순서 · 진행 방식에 맞지 않는 장소를 막는다")
    void stageGuideRejectsMismatchedInput() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        expect(hr.put("/api/recruitments/" + id + "/posting/stages", Map.of("stages", List.of(
                stage("서류 전형", "DOCUMENT"), stage("코딩테스트", "ASSESSMENT"), stage("1차 면접", "INTERVIEW")))), 200);
        JsonNode guides = json(expect(hr.get("/api/recruitments/" + id + "/stage-guides"), 200));
        String coding = "/api/stages/" + guides.get(0).path("stageId").asString() + "/guide";
        String interview = "/api/stages/" + guides.get(1).path("stageId").asString() + "/guide";

        assertThat(guideError(hr, coding, Map.of("schedule", day(-1)))).isEqualTo("GUIDE_DATE_PAST");
        expect(hr.put(coding, guide(Map.of("schedule", "2026/11/03"))), 400);
        expect(hr.put(coding, guide(Map.of("schedule", day(5), "method", "OFFLINE", "place", "본사 5층"))), 200);
        assertThat(guideError(hr, interview, Map.of("schedule", day(5)))).isEqualTo("GUIDE_DATE_ORDER");
        assertThat(guideError(hr, interview, Map.of("schedule", day(4)))).isEqualTo("GUIDE_DATE_ORDER");
        assertThat(guideError(hr, interview, Map.of("method", "ONLINE", "place", "meet.example.com")))
                .isEqualTo("GUIDE_LINK_INVALID");
        assertThat(guideError(hr, interview, Map.of("method", "OFFLINE"))).isEqualTo("GUIDE_PLACE_REQUIRED");
        assertThat(guideError(hr, interview, Map.of("place", "본사"))).isEqualTo("GUIDE_METHOD_REQUIRED");
        expect(hr.put(interview, guide(Map.of("preparation", "x".repeat(501)))), 400);

        expect(hr.put(interview, guide(Map.of("schedule", day(7), "method", "ONLINE",
                "place", "https://meet.example.com/abc"))), 200);
        assertThat(guideError(hr, coding, Map.of("schedule", day(8), "method", "OFFLINE", "place", "본사 5층")))
                .isEqualTo("GUIDE_DATE_ORDER");
    }

    /** 오늘에서 며칠 뒤 (YYYY-MM-DD). */
    private static String day(int days) {
        return LocalDate.now().plusDays(days).toString();
    }

    /** 안내 요청 본문. 주지 않은 글 칸은 비우고, 일정 · 진행 방식은 정하지 않은 것(null)으로 둔다. */
    private static Map<String, Object> guide(Map<String, Object> values) {
        Map<String, Object> guide = new HashMap<>(Map.of("place", "", "preparation", "", "note", ""));
        guide.putAll(values);
        return guide;
    }

    private static String guideError(TestApi hr, String path, Map<String, Object> values) throws Exception {
        return json(expect(hr.put(path, guide(values)), 400)).path("code").asString();
    }

    private static Map<String, String> stage(String name, String type) {
        return Map.of("name", name, "type", type);
    }

    @Test
    @DisplayName("전형별 안내는 첫 전형을 빼고 보여 주고, AI로 전형 절차를 바꿔도 이름이 같은 전형은 안내를 이어 받는다")
    void stageGuidesSurviveStageChanges() throws Exception {
        TestApi hr = newHr();
        String id = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        expect(hr.post(base + "/ai-requests", Map.of("message", "전형은 서류, 1차 면접 순으로 해줘")), 200);
        expect(hr.post(base + "/suggestion/apply", null), 200);
        JsonNode guides = json(expect(hr.get("/api/recruitments/" + id + "/stage-guides"), 200));
        assertThat(guides.size()).isEqualTo(1);
        assertThat(guides.get(0).path("name").asString()).isEqualTo("1차 면접");
        String interview = guides.get(0).path("stageId").asString();

        assertThat(guides.get(0).path("missing").toString())
                .isEqualTo("[\"일정\",\"진행 방식\",\"장소·접속 링크\",\"준비 사항\"]");

        JsonNode saved = json(expect(hr.put("/api/stages/" + interview + "/guide", Map.of("schedule", day(3),
                "method", "ONLINE", "place", "", "preparation", " 신분증 ", "note", "")), 200));
        assertThat(saved.path("guide").path("schedule").asString()).isEqualTo(day(3));
        assertThat(saved.path("guide").path("preparation").asString()).isEqualTo("신분증");
        assertThat(saved.path("missing").toString()).isEqualTo("[\"장소·접속 링크\"]");
        assertThat(saved.path("notifiedCount").asInt()).isZero();

        expect(hr.post(base + "/ai-requests", Map.of("message", "전형은 서류, 코딩테스트, 1차 면접 순으로 해줘")), 200);
        expect(hr.post(base + "/suggestion/apply", null), 200);
        JsonNode changed = json(expect(hr.get("/api/recruitments/" + id + "/stage-guides"), 200));
        assertThat(changed.get(0).path("name").asString()).isEqualTo("코딩테스트");
        assertThat(changed.get(0).path("guide").path("schedule").isNull()).isTrue();
        assertThat(changed.get(1).path("guide").path("method").asString()).isEqualTo("ONLINE");

        String guidePath = "/api/stages/" + changed.get(1).path("stageId").asString() + "/guide";
        expect(newHr().put(guidePath, Map.of("place", "", "preparation", "", "note", "")), 404);
    }

    @Test
    @DisplayName("접수 확인 메일은 설정의 양식 하나로 모든 공고에 쓰고, 보내는 때의 양식에 지원자 값을 채워 보낸다")
    void receiptMailFollowsCompanySettings() throws Exception {
        TestApi hr = newHr();
        String settings = "/api/companies/me/receipt-template";
        JsonNode template = json(expect(hr.get(settings), 200));
        assertThat(template.path("subject").asString()).isEqualTo("[{회사명}] {공고명} 지원이 접수되었습니다");
        assertThat(template.path("body").asString()).contains("{지원자명}님", "지원번호 {지원번호}번");
        assertThat(template.path("requiredText").asString()).startsWith("본 메일은 발신 전용입니다.");
        assertThat(json(expect(hr.get(settings + "/preview"), 200)).path("html").asString())
                .contains("홍길동님, 테스트 기업 예시 공고 채용에 지원해 주셔서 감사합니다.");

        expect(hr.put(settings, Map.of("subject", " ", "body", "본문")), 400);
        expect(hr.put(settings, Map.of("subject", "[{회사명}] 지원 확인",
                "body", "{지원자명}님, {공고명} 지원번호는 {지원번호}번입니다.")), 200);
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        assertThat(draft.has("receipt")).isFalse();
        expect(hr.put(base, Map.of("title", "결제 백엔드 개발자", "jobCategory", "", "employmentType", "", "career", "",
                "location", "", "intro", "", "duties", List.of(), "qualifications", List.of(), "preferred", List.of(),
                "benefits", List.of())), 200);
        JsonNode preview = json(expect(hr.get(base + "/receipt/preview"), 200));
        assertThat(preview.path("subject").asString()).isEqualTo("[테스트 기업] 지원 확인");
        assertThat(preview.path("html").asString()).contains(">지원 확인</div>",
                "홍길동님, 결제 백엔드 개발자 지원번호는 1번입니다.", "본 메일은 발신 전용입니다.");

        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);
        expect(hr.put(settings, Map.of("subject", "[{회사명}] {지원자명}님 지원 확인",
                "body", "{지원자명}님, {공고명}에 지원해 주셔서 감사합니다.")), 200);

        Map<String, Object> form = TestFixtures.form("receipt@example.com", false);
        form.put("name", "김하늘");
        expect(anonymous().multipart("/api/public/postings/" + draft.path("postingId").asString() + "/applications",
                form), 201);
        assertThat(awaitMail("receipt@example.com")).isEqualTo("receipt@example.com|[테스트 기업] 김하늘님 지원 확인|"
                + "김하늘님, 결제 백엔드 개발자에 지원해 주셔서 감사합니다.\n\n본 메일은 발신 전용입니다. 지원자 정보는 채용 목적으로만 이용됩니다.");
        assertThat(mail.html).anySatisfy(html -> assertThat(html).contains(">테스트 기업</td>",
                "김하늘님, 결제 백엔드 개발자에 지원해 주셔서 감사합니다."));
        expect(newHr().get(settings), 200);
    }

    /** 접수 확인 메일은 접수가 끝난 뒤 따로 보내져 잠깐 기다린다. */
    private String awaitMail(String to) throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (Instant.now().isBefore(deadline)) {
            for (String sent : mail.sent) {
                if (sent.startsWith(to + "|")) {
                    return sent;
                }
            }
            Thread.sleep(100);
        }
        throw new AssertionError("Receipt mail was not sent.");
    }

    @Test
    @DisplayName("게시하면 채용 페이지가 열리고 전형 구성은 잠기며, 마감하면 첫 전형이 시작된다")
    void publishOpensCareersPageAndCloseStartsFirstStage() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String id = draft.path("recruitmentId").asString();
        String postingId = draft.path("postingId").asString();
        String base = "/api/recruitments/" + id + "/posting";
        JsonNode content = draft.path("content");
        expect(hr.put(base, Map.of("title", "백엔드 개발자 (Java/Spring)", "jobCategory", "개발 › 백엔드",
                "employmentType", "정규직", "career", "경력 3년 이상", "location", "서울 강남구",
                "intro", content.path("intro").asString(), "duties", List.of("결제 시스템 개발"),
                "qualifications", List.of("Java 3년 이상"), "preferred", List.of(), "benefits", List.of())), 200);

        expect(anonymous().get("/api/public/postings/" + postingId), 404);
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        JsonNode published = json(expect(hr.post(base + "/publish", Map.of(
                "openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(7, ChronoUnit.DAYS).toString())), 200));
        assertThat(published.path("status").asString()).isEqualTo("PUBLISHED");

        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + postingId), 200));
        assertThat(careers.path("state").asString()).isEqualTo("OPEN");
        assertThat(careers.path("companyAddress").asString()).isEmpty();
        // 회사 주소는 공고 내용이 아니라 회사 정보라, 게시한 뒤에 바꿔도 채용 페이지에 지금 주소가 보인다
        expect(hr.put("/api/companies/me/profile", Map.of("intro", "", "culture", "", "talents", List.of(),
                "benefits", List.of(), "address", "경기도 성남시 분당구 판교역로 1")), 200);
        assertThat(json(expect(anonymous().get("/api/public/postings/" + postingId), 200)).path("companyAddress")
                .asString()).isEqualTo("경기도 성남시 분당구 판교역로 1");
        assertThat(careers.path("content").path("title").asString()).isEqualTo("백엔드 개발자 (Java/Spring)");

        JsonNode locked = done(expect(hr.post(base + "/ai-requests",
                Map.of("message", "전형은 서류, 1차 면접 순으로 해줘")), 200));
        assertThat(locked.path("reply").asString()).contains("게시한 공고");

        JsonNode closed = json(expect(hr.post(base + "/close", null), 200));
        assertThat(closed.path("status").asString()).isEqualTo("IN_PROGRESS");
        assertThat(json(expect(anonymous().get("/api/public/postings/" + postingId), 200))
                .path("state").asString()).isEqualTo("CLOSED");
        expect(newHr().get(base), 404);
    }

    @Test
    @DisplayName("지원서 구성을 저장하면 빈 문항 ID를 채우고 다시 읽어도 같다")
    void savesApplicationForm() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        assertThat(draft.path("applicationForm").isNull()).isTrue();

        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL", question(null, "지원 동기", 500)));
        JsonNode saved = json(expect(hr.put(base, content), 200)).path("applicationForm");
        assertThat(saved.path("files").asString()).isEqualTo("OPTIONAL");
        assertThat(saved.path("questions").get(0).path("id").asString()).isNotBlank();
        assertThat(saved.path("sections").get(1).path("skills").asBoolean()).isTrue();
        assertThat(json(expect(hr.get(base), 200)).path("applicationForm")).isEqualTo(saved);
    }

    @Test
    @DisplayName("교육, 활동 칸이 생기기 전에 저장한 구성은 리비전이 그 칸을 꺼서 자격 앞에 넣고, 다시 돌려도 한 번만 넣는다")
    void migrationAddsActivitySectionToSavedForms() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String recruitmentId = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + recruitmentId + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL", question("q1", "지원 동기", 500)));
        expect(hr.put(base, content), 200);
        jdbc.update("""
                update job_postings set application_form = jsonb_set(application_form, '{sections}',
                  (select jsonb_agg(s) from jsonb_array_elements(application_form->'sections') s
                   where s->>'kind' <> 'ACTIVITY'))
                where recruitment_id = ?::uuid""", recruitmentId);
        String migration = new String(getClass().getResourceAsStream(
                "/db/migration/V70__application_form_activity.sql").readAllBytes(), StandardCharsets.UTF_8);

        jdbc.execute(migration);
        jdbc.execute(migration);

        JsonNode form = json(expect(hr.get(base), 200)).path("applicationForm");
        assertThat(form.path("sections").valueStream().map(section -> section.path("kind").asString()).toList())
                .containsExactly("CAREER", "PROJECT", "EDUCATION", "AWARD", "ACTIVITY", "CERTIFICATE",
                        "LANGUAGE");
        assertThat(form.path("sections").get(4).path("enabled").asBoolean()).isFalse();
        content.put("applicationForm", form);
        expect(hr.put(base, content), 200);
    }

    @Test
    @DisplayName("어학 칸이 생기기 전에 저장한 구성은 리비전이 그 칸을 꺼서 맨 뒤에 넣고, 다시 돌려도 한 번만 넣는다")
    void migrationAddsLanguageSectionToSavedForms() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String recruitmentId = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + recruitmentId + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL", question("q1", "지원 동기", 500)));
        expect(hr.put(base, content), 200);
        jdbc.update("""
                update job_postings set application_form = jsonb_set(application_form, '{sections}',
                  (select jsonb_agg(s) from jsonb_array_elements(application_form->'sections') s
                   where s->>'kind' <> 'LANGUAGE'))
                where recruitment_id = ?::uuid""", recruitmentId);
        String migration = new String(getClass().getResourceAsStream(
                "/db/migration/V71__application_form_language.sql").readAllBytes(), StandardCharsets.UTF_8);

        jdbc.execute(migration);
        jdbc.execute(migration);

        JsonNode form = json(expect(hr.get(base), 200)).path("applicationForm");
        assertThat(form.path("sections").valueStream().map(section -> section.path("kind").asString()).toList())
                .containsExactly("CAREER", "PROJECT", "EDUCATION", "ACTIVITY", "AWARD", "CERTIFICATE",
                        "LANGUAGE");
        assertThat(form.path("sections").get(6).path("enabled").asBoolean()).isFalse();
        content.put("applicationForm", form);
        expect(hr.put(base, content), 200);
    }

    @Test
    @DisplayName("수상 칸이 생기기 전에 저장한 구성은 리비전이 그 칸을 꺼서 교육, 활동 칸 뒤에 넣고, 다시 돌려도 한 번만 넣는다")
    void migrationAddsAwardSectionToSavedForms() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String recruitmentId = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + recruitmentId + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL", question("q1", "지원 동기", 500)));
        expect(hr.put(base, content), 200);
        jdbc.update("""
                update job_postings set application_form = jsonb_set(application_form, '{sections}',
                  (select jsonb_agg(s) from jsonb_array_elements(application_form->'sections') s
                   where s->>'kind' <> 'AWARD'))
                where recruitment_id = ?::uuid""", recruitmentId);
        String migration = new String(getClass().getResourceAsStream(
                "/db/migration/V74__application_form_award.sql").readAllBytes(), StandardCharsets.UTF_8);

        jdbc.execute(migration);
        jdbc.execute(migration);

        JsonNode form = json(expect(hr.get(base), 200)).path("applicationForm");
        assertThat(form.path("sections").valueStream().map(section -> section.path("kind").asString()).toList())
                .containsExactly("CAREER", "PROJECT", "EDUCATION", "ACTIVITY", "AWARD", "CERTIFICATE",
                        "LANGUAGE");
        assertThat(form.path("sections").get(4).path("enabled").asBoolean()).isFalse();
        content.put("applicationForm", form);
        expect(hr.put(base, content), 200);
    }

    @Test
    @DisplayName("지원서 구성을 빼고 공고를 저장하면 저장된 구성을 그대로 둔다")
    void omittedApplicationFormKeepsSaved() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "REQUIRED", question("q1", "지원 동기", 500)));
        JsonNode saved = json(expect(hr.put(base, content), 200)).path("applicationForm");
        assertThat(saved.path("files").asString()).isEqualTo("REQUIRED");

        content.remove("applicationForm");
        assertThat(json(expect(hr.put(base, content), 200)).path("applicationForm")).isEqualTo(saved);
    }

    @Test
    @DisplayName("개인 조건을 묻는 회사 문항은 저장하지 않는다")
    void blockedQuestionIsRejected() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL", question("q1", "결혼 여부를 적어 주세요", 100)));

        JsonNode rejected = json(expect(hr.put(base, content), 400));
        assertThat(rejected.path("code").asString()).isEqualTo("BLOCKED_QUESTION");
        assertThat(json(expect(hr.get(base), 200)).path("applicationForm").isNull()).isTrue();
    }

    @Test
    @DisplayName("블라인드 채용은 지원서 구성에서 학력 칸을 켤 수 없다")
    void blindPostingCannotTurnOnEducation() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        Map<String, Object> content = postingBody();
        content.put("blind", true);
        content.put("applicationForm", form(true, "OPTIONAL"));

        assertThat(json(expect(hr.put(base, content), 400)).path("code").asString()).isEqualTo("INVALID_FORM");
        content.put("blind", false);
        expect(hr.put(base, content), 200);
    }

    @Test
    @DisplayName("채용 페이지는 게시한 지원서 구성을 보여 주고, 구성이 없는 공고는 null이다")
    void publicPostingShowsForm() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String base = "/api/recruitments/" + draft.path("recruitmentId").asString() + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "NONE", question("q1", "지원 동기", 800)));
        JsonNode saved = json(expect(hr.put(base, content), 200)).path("applicationForm");
        Instant now = Instant.now();
        TestFixtures.confirmCriteria(hr, base);
        expect(hr.post(base + "/publish", Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString())), 200);

        JsonNode careers = json(expect(anonymous().get("/api/public/postings/" + draft.path("postingId").asString()),
                200));
        assertThat(careers.path("applicationForm")).isEqualTo(saved);
        TestFixtures.Posting legacy = TestFixtures.publish(hr, false);
        assertThat(json(expect(anonymous().get("/api/public/postings/" + legacy.postingId()), 200))
                .path("applicationForm").isNull()).isTrue();
    }

    @Test
    @DisplayName("구성이 있는 공고에 필수 서류 수정안을 적용하면 파일 필수와 자격 칸 필수로 옮긴다")
    void suggestionDocumentsMoveIntoForm() throws Exception {
        TestApi hr = newHr();
        UUID id = UUID.fromString(json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId")
                .asString());
        String base = "/api/recruitments/" + id + "/posting";
        Map<String, Object> content = postingBody();
        content.put("applicationForm", form(false, "OPTIONAL"));
        expect(hr.put(base, content), 200);
        PostingContent current = postings.draftContext(hr.companyId(), id).content();
        postings.suggest(hr.companyId(), id, new PostingSuggestion(current, null,
                EnumSet.of(DocumentType.PORTFOLIO, DocumentType.CERTIFICATE), List.of("requiredDocuments")));

        JsonNode applied = json(expect(hr.post(base + "/suggestion/apply", null), 200));
        JsonNode form = applied.path("applicationForm");
        assertThat(form.path("files").asString()).isEqualTo("REQUIRED");
        assertThat(form.path("sections").get(5).path("kind").asString()).isEqualTo("CERTIFICATE");
        assertThat(form.path("sections").get(5).path("enabled").asBoolean()).isTrue();
        assertThat(form.path("sections").get(5).path("required").asBoolean()).isTrue();
        assertThat(documentRows(applied.path("documents")))
                .containsExactly("지원서 직접 작성||true", "이력서나 포트폴리오|PDF|true",
                        "경험기술서|PDF|false");
    }

    @Test
    @DisplayName("구성이 있는 공고의 제출 서류는 직접 쓰는 지원서와 구성의 파일 정책이다. 자기소개서 PDF를 받지 않는다")
    void formPostingDocumentsFollowForm() throws Exception {
        TestApi hr = newHr();
        String base = "/api/recruitments/" + json(expect(hr.post("/api/recruitments", null), 201))
                .path("recruitmentId").asString() + "/posting";
        Map<String, Object> content = postingBody();

        content.put("applicationForm", form(false, "OPTIONAL"));
        assertThat(documentRows(json(expect(hr.put(base, content), 200)).path("documents")))
                .containsExactly("지원서 직접 작성||true", "이력서 · 포트폴리오|PDF|false",
                        "경험기술서|PDF|false");
        content.put("applicationForm", form(false, "REQUIRED"));
        assertThat(documentRows(json(expect(hr.put(base, content), 200)).path("documents")))
                .containsExactly("지원서 직접 작성||true", "이력서나 포트폴리오|PDF|true",
                        "경험기술서|PDF|false");
        content.put("applicationForm", form(false, "NONE"));
        assertThat(documentRows(json(expect(hr.put(base, content), 200)).path("documents")))
                .containsExactly("지원서 직접 작성||true");
    }

    /** 제출 서류 한 줄을 "이름|형식|필수"로 적는다. */
    private static List<String> documentRows(JsonNode documents) {
        List<String> rows = new ArrayList<>();
        documents.forEach(document -> rows.add(document.path("label").asString() + "|"
                + document.path("format").asString() + "|" + document.path("required").asBoolean()));
        return rows;
    }

    private static Map<String, Object> postingBody() {
        return new HashMap<>(Map.of("title", "백엔드 개발자", "jobCategory", "개발", "employmentType", "정규직",
                "career", "신입", "location", "서울", "intro", "", "duties", List.of("결제 개발"),
                "qualifications", List.of("Java 기초 지식"), "preferred", List.of(), "benefits", List.of()));
    }

    private static Map<String, Object> form(boolean education, String files, Map<?, ?>... questions) {
        return Map.of("sections", List.of(
                Map.of("kind", "CAREER", "enabled", true, "required", false, "skills", false),
                Map.of("kind", "PROJECT", "enabled", true, "required", false, "skills", true),
                Map.of("kind", "EDUCATION", "enabled", education, "required", false, "skills", false),
                Map.of("kind", "ACTIVITY", "enabled", true, "required", false, "skills", false),
                Map.of("kind", "AWARD", "enabled", true, "required", false, "skills", false),
                Map.of("kind", "CERTIFICATE", "enabled", true, "required", false, "skills", false),
                Map.of("kind", "LANGUAGE", "enabled", true, "required", false, "skills", false)),
                "files", files, "questions", List.of(questions));
    }

    private static Map<String, Object> question(String id, String text, int maxLength) {
        Map<String, Object> question = new HashMap<>(Map.of("text", text, "maxLength", maxLength));
        question.put("id", id);
        return question;
    }
}
