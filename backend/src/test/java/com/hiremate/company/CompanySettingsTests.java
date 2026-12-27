package com.hiremate.company;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;

class CompanySettingsTests extends IntegrationTest {

    private static final String EVALUATION = "/api/companies/me/evaluation-settings";

    @Autowired
    private CompanyService companies;

    @Autowired
    private PlatformTransactionManager transactionManager;

    @Test
    @DisplayName("인재상 분석 결과를 저장해도 동시에 수정한 공고 안내 문구를 유지한다")
    void cultureFactorsKeepConcurrentlyUpdatedPostingSettings() throws Exception {
        TestApi hr = newHr();
        Talent factor = new Talent("협업", "동료와 문제를 해결한다");
        new TransactionTemplate(transactionManager).executeWithoutResult(transaction -> {
            companies.profile(hr.companyId());
            CompletableFuture.runAsync(() -> companies.updatePostingSettings(hr.companyId(), "간결한 문장",
                    List.of("채용 일정은 바뀔 수 있어요."))).orTimeout(10, TimeUnit.SECONDS).join();
            assertThat(companies.recordCultureFactors(hr.companyId(), "", List.of(factor))).isTrue();
        });

        PostingSettings settings = companies.postingSettings(hr.companyId());
        assertThat(settings.writingStyle()).isEqualTo("간결한 문장");
        assertThat(settings.requiredNotices()).containsExactly("채용 일정은 바뀔 수 있어요.");
        assertThat(companies.factors(hr.companyId())).containsExactly(factor);
        JsonNode posting = json(expect(hr.post("/api/recruitments", null), 201));
        assertThat(posting.path("notices").size()).isEqualTo(1);
        assertThat(posting.path("notices").get(0).asString()).isEqualTo("채용 일정은 바뀔 수 있어요.");
    }

    @Test
    @DisplayName("회사 소개를 저장하고 다시 불러온다. 주소는 빼고 보내면 빈 글이고, 앞뒤 빈칸은 지운다")
    void savesProfile() throws Exception {
        TestApi hr = newHr();
        JsonNode empty = json(expect(hr.get("/api/companies/me/profile"), 200));
        assertThat(empty.path("name").asString()).isEqualTo("테스트 기업");
        assertThat(empty.path("talents").size()).isZero();
        assertThat(empty.path("address").asString()).isEmpty();

        expect(hr.put("/api/companies/me/profile", Map.of(
                "intro", "결제 인프라를 만드는 핀테크 기업이에요.",
                "culture", "작은 팀이 스스로 정해요.",
                "talents", List.of(Map.of("title", "고객 신뢰를 최우선으로", "description", "책임감")),
                "benefits", List.of("유연 근무", "점심 식대"))), 200);

        JsonNode saved = json(expect(hr.get("/api/companies/me/profile"), 200));
        assertThat(saved.path("intro").asString()).isEqualTo("결제 인프라를 만드는 핀테크 기업이에요.");
        assertThat(saved.path("talents").get(0).path("title").asString()).isEqualTo("고객 신뢰를 최우선으로");
        assertThat(saved.path("benefits").size()).isEqualTo(2);
        assertThat(saved.path("address").asString()).isEmpty();

        expect(hr.put("/api/companies/me/profile", Map.of("intro", "", "culture", "", "talents", List.of(),
                "benefits", List.of(), "address", " 서울특별시 강남구 테헤란로 123, 4층 ")), 200);
        assertThat(json(expect(hr.get("/api/companies/me/profile"), 200)).path("address").asString())
                .isEqualTo("서울특별시 강남구 테헤란로 123, 4층");
        expect(hr.put("/api/companies/me/profile", Map.of("intro", "", "culture", "", "talents", List.of(),
                "benefits", List.of(), "address", "가".repeat(201))), 400);
    }

    @Test
    @DisplayName("채용 공고 설정은 작성 스타일과 필수 안내 문구를 저장한다")
    void savesPostingSettings() throws Exception {
        TestApi hr = newHr();
        expect(hr.put("/api/companies/me/posting-settings", Map.of(
                "writingStyle", "짧고 친근한 존댓말", "requiredNotices", List.of("채용 일정은 바뀔 수 있어요."))), 200);

        JsonNode settings = json(expect(hr.get("/api/companies/me/posting-settings"), 200));
        assertThat(settings.path("writingStyle").asString()).isEqualTo("짧고 친근한 존댓말");
        assertThat(settings.path("requiredNotices").get(0).asString()).isEqualTo("채용 일정은 바뀔 수 있어요.");
    }

    @Test
    @DisplayName("영역 비중은 높음, 낮음, 보통에서, 중요도는 보통에서 시작하고, 회사 글에서 뽑은 인재상까지 중요도를 정한다")
    void savesEvaluationSettings() throws Exception {
        TestApi hr = newHr();
        profile(hr, "", "협업");
        assertThat(companies.recordCultureFactors(hr.companyId(), "", List.of(new Talent("끈기", "")))).isTrue();
        JsonNode first = json(expect(hr.get(EVALUATION), 200));
        assertLevels(first, "HIGH", "LOW", "NORMAL");
        assertThat(first.path("talents")).extracting(talent -> talent.path("title").asString())
                .containsExactly("협업", "끈기");
        assertThat(first.path("talents")).extracting(talent -> talent.path("importance").asString())
                .containsOnly("NORMAL");
        assertThat(first.path("talents")).extracting(talent -> talent.path("fromCompanyText").asBoolean())
                .containsExactly(false, true);

        expect(hr.put(EVALUATION, evaluation("NORMAL", "LOW", "HIGH",
                Map.of("협업", "HIGH", "끈기", "LOW", "없는 인재상", "HIGH"))), 200);

        JsonNode saved = json(expect(hr.get(EVALUATION), 200));
        assertLevels(saved, "NORMAL", "LOW", "HIGH");
        assertThat(saved.path("talents")).extracting(talent -> talent.path("importance").asString())
                .containsExactly("HIGH", "LOW");
        // 지금 없는 인재상의 중요도는 저장하지 않아, 나중에 같은 이름이 생겨도 보통이다
        profile(hr, "", "협업", "없는 인재상");
        assertThat(json(expect(hr.get(EVALUATION), 200)).path("talents").get(1).path("importance").asString())
                .isEqualTo("NORMAL");
        assertLevels(json(expect(newHr().get(EVALUATION), 200)), "HIGH", "LOW", "NORMAL");
    }

    @Test
    @DisplayName("영역 비중은 세 영역 모두 높음, 보통, 낮음 중 하나여야 하고, 모두 같은 단계여도 된다")
    void rejectsInvalidAreaLevels() throws Exception {
        TestApi hr = newHr();
        List<Map<String, Object>> invalid = List.of(
                Map.of("talents", List.of()),
                Map.of("levels", Map.of("qualification", "HIGH", "preference", "LOW"), "talents", List.of()),
                evaluation("HIGH", "LOW", "NONE", Map.of()),
                // 예전 화면이 보내는 퍼센트
                Map.of("areas", Map.of("qualification", 50, "preference", 20, "talent", 30), "talents", List.of()),
                Map.of("levels", Map.of("qualification", 50, "preference", 20, "talent", 30), "talents", List.of()));
        for (Map<String, Object> body : invalid) {
            assertThat(json(expect(hr.put(EVALUATION, body), 400)).path("code").asString()).isEqualTo("INVALID_INPUT");
        }
        assertLevels(json(expect(hr.get(EVALUATION), 200)), "HIGH", "LOW", "NORMAL");
        assertLevels(json(expect(hr.put(EVALUATION, evaluation("LOW", "LOW", "LOW", Map.of())), 200)),
                "LOW", "LOW", "LOW");
    }

    @Test
    @DisplayName("회사 글에서 뽑은 인재상이 잠깐 빠진 사이에 저장해도 그 인재상의 중요도는 남는다")
    void keepsMarksOfTalentsMissingForNow() throws Exception {
        TestApi hr = newHr();
        assertThat(companies.recordCultureFactors(hr.companyId(), "", List.of(new Talent("끈기", "")))).isTrue();
        expect(hr.put(EVALUATION, evaluation("HIGH", "LOW", "NORMAL", Map.of("끈기", "HIGH"))), 200);
        assertThat(companies.recordCultureFactors(hr.companyId(), "", List.of())).isTrue();
        expect(hr.put(EVALUATION, evaluation("HIGH", "LOW", "LOW", Map.of())), 200);

        assertThat(companies.recordCultureFactors(hr.companyId(), "", List.of(new Talent("끈기", "")))).isTrue();

        JsonNode settings = json(expect(hr.get(EVALUATION), 200));
        assertLevels(settings, "HIGH", "LOW", "LOW");
        assertThat(settings.path("talents").get(0).path("importance").asString()).isEqualTo("HIGH");
    }

    private static void profile(TestApi hr, String intro, String... talents) throws Exception {
        expect(hr.put("/api/companies/me/profile", Map.of("intro", intro, "culture", "", "talents",
                Arrays.stream(talents).map(title -> Map.of("title", title, "description", "")).toList(),
                "benefits", List.of())), 200);
    }

    private static Map<String, Object> evaluation(String qualification, String preference, String talent,
            Map<String, String> talents) {
        return Map.of("levels", Map.of("qualification", qualification, "preference", preference, "talent", talent),
                "talents", talents.entrySet().stream()
                        .map(entry -> Map.of("title", entry.getKey(), "importance", entry.getValue())).toList());
    }

    private static void assertLevels(JsonNode settings, String qualification, String preference, String talent) {
        JsonNode levels = settings.path("levels");
        assertThat(List.of(levels.path("qualification").asString(), levels.path("preference").asString(),
                levels.path("talent").asString())).containsExactly(qualification, preference, talent);
    }

    @Test
    @DisplayName("안내 메일 양식은 기본 양식 네 가지에서 시작하고 유형별로 바꾼다")
    void updatesNoticeTemplates() throws Exception {
        TestApi hr = newHr();
        JsonNode defaults = json(expect(hr.get("/api/companies/me/notice-templates"), 200));
        assertThat(defaults.size()).isEqualTo(4);
        assertThat(defaults.get(0).path("type").asString()).isEqualTo("NEXT_STAGE");

        expect(hr.put("/api/companies/me/notice-templates/REJECT", Map.of("subject", "[{회사명}] 결과 안내",
                "greeting", "{지원자명}님", "aiGuide", "결과", "closing", "드림", "requiredText", "발신 전용")), 200);

        JsonNode updated = json(expect(hr.get("/api/companies/me/notice-templates"), 200));
        assertThat(updated.get(1).path("subject").asString()).isEqualTo("[{회사명}] 결과 안내");
        assertThat(updated.get(0).path("subject").asString()).isEqualTo("[{회사명}] {전형명} 결과 안내");
    }

    @Test
    @DisplayName("참고 자료는 PDF만 올리고 내려받고 지운다")
    void managesReferencePdfs() throws Exception {
        TestApi hr = newHr();
        byte[] pdf = "%PDF-1.4 company".getBytes(StandardCharsets.UTF_8);
        JsonNode uploaded = json(expect(hr.multipart("/api/companies/me/files?category=INTRO",
                Map.of("file", new TestApi.FilePart("회사소개서.pdf", "application/pdf", pdf))), 201));
        String fileId = uploaded.path("fileId").asString();

        JsonNode list = json(expect(hr.get("/api/companies/me/files?category=INTRO"), 200));
        assertThat(list.get(0).path("name").asString()).isEqualTo("회사소개서.pdf");
        assertThat(hr.getBytes("/api/companies/me/files/" + fileId + "/content").body()).isEqualTo(pdf);

        expect(hr.multipart("/api/companies/me/files?category=INTRO",
                Map.of("file", new TestApi.FilePart("a.pdf", "application/pdf", new byte[] {1, 2, 3}))), 400);

        expect(hr.delete("/api/companies/me/files/" + fileId), 204);
        assertThat(json(expect(hr.get("/api/companies/me/files?category=INTRO"), 200)).size()).isZero();
        expect(newHr().get("/api/companies/me/files/" + fileId + "/content"), 404);
    }
}
