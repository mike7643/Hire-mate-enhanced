package com.hiremate.posting;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import tools.jackson.databind.JsonNode;

class PostingCriteriaTests extends IntegrationTest {

    @Autowired
    private PostingService postings;

    private static Map<String, Object> content(List<String> qualifications, List<String> preferred) {
        return new HashMap<>(Map.of("title", "백엔드 개발자", "jobCategory", "개발", "employmentType", "정규직",
                "career", "경력 무관", "location", "서울", "intro", "", "duties", List.of("결제 시스템 개발"),
                "qualifications", qualifications, "preferred", preferred, "benefits", List.of()));
    }

    private static Map<String, Object> input(String category, String text, String type, String met, String partial,
            String unmet) {
        Map<String, Object> input = new HashMap<>(Map.of("category", category, "text", text, "criterionType", type,
                "met", met, "unmet", unmet));
        input.put("partial", partial);
        return input;
    }

    private static Map<String, Object> period() {
        Instant now = Instant.now();
        return Map.of("openAt", now.minus(1, ChronoUnit.HOURS).toString(),
                "closeAt", now.plus(3, ChronoUnit.DAYS).toString());
    }

    @Test
    @DisplayName("담당자가 모든 줄의 기준을 확인해야 게시하고, 확인한 기준으로 판정 기준을 만든다")
    void publishNeedsConfirmedCriteria() throws Exception {
        TestApi hr = newHr();
        JsonNode draft = json(expect(hr.post("/api/recruitments", null), 201));
        String recruitmentId = draft.path("recruitmentId").asString();
        String base = "/api/recruitments/" + recruitmentId + "/posting";
        JsonNode saved = json(expect(hr.put(base, content(List.of("컴퓨터 관련 전공 학사 이상"), List.of("결제 연동 경험"))),
                200));
        assertThat(saved.path("criteriaConfirmed").asBoolean()).isFalse();

        // 기준이 없는 줄: 초안도 없다
        JsonNode empty = json(expect(hr.get(base + "/criteria"), 200));
        assertThat(empty.path("locked").asBoolean()).isFalse();
        assertThat(empty.path("lines")).hasSize(2);
        assertThat(empty.path("lines").get(0).path("drafted").asBoolean()).isFalse();
        assertThat(json(expect(hr.post(base + "/publish", period()), 409)).path("code").asString())
                .isEqualTo("CRITERIA_NOT_CONFIRMED");

        // AI 초안은 확인이 아니다
        JsonNode drafted = json(expect(hr.post(base + "/criteria/draft", null), 200));
        assertThat(drafted.path("confirmed").asBoolean()).isFalse();
        assertThat(drafted.path("lines").get(0).path("drafted").asBoolean()).isTrue();
        assertThat(drafted.path("lines").get(0).path("confirmed").asBoolean()).isFalse();
        expect(hr.post(base + "/publish", period()), 409);

        // 줄이 빠졌거나 기준을 비우면 확인하지 않는다
        Map<String, Object> first = input("QUALIFICATION", "컴퓨터 관련 전공 학사 이상", "CONDITION",
                "학사 이상 졸업이 적혀 있다", null, "졸업이 적혀 있지 않다");
        assertThat(json(expect(hr.put(base + "/criteria", Map.of("lines", List.of(first))), 409)).path("code")
                .asString()).isEqualTo("CRITERIA_CHANGED");
        Map<String, Object> noPartial = input("PREFERENCE", "결제 연동 경험", "COMPOSITE", "설계와 구현을 했다", " ",
                "기록이 없다");
        assertThat(json(expect(hr.put(base + "/criteria", Map.of("lines", List.of(first, noPartial))), 400))
                .path("code").asString()).isEqualTo("CRITERIA_INCOMPLETE");

        Map<String, Object> second = input("PREFERENCE", "결제 연동 경험", "COMPOSITE", "설계와 구현을 했다",
                "둘 가운데 하나만 했다", "기록이 없다");
        JsonNode confirmed = json(expect(hr.put(base + "/criteria", Map.of("lines", List.of(first, second))), 200));
        assertThat(confirmed.path("confirmed").asBoolean()).isTrue();
        assertThat(json(expect(hr.get(base), 200)).path("criteriaConfirmed").asBoolean()).isTrue();
        // 다른 기업은 보거나 확인할 수 없다
        expect(newHr().get(base + "/criteria"), 404);
        expect(newHr().post(base + "/criteria/draft", null), 404);
        expect(newHr().put(base + "/criteria", Map.of("lines", List.of(first, second))), 404);

        // 줄을 고치면 그 줄은 다시 확인을 받는다
        expect(hr.put(base, content(List.of("컴퓨터 관련 전공 학사 이상"), List.of("결제 연동 설계 경험"))), 200);
        JsonNode changed = json(expect(hr.get(base + "/criteria"), 200));
        assertThat(changed.path("confirmed").asBoolean()).isFalse();
        assertThat(changed.path("lines").get(0).path("confirmed").asBoolean()).isTrue();
        assertThat(changed.path("lines").get(1).path("drafted").asBoolean()).isFalse();
        expect(hr.post(base + "/publish", period()), 409);
        expect(hr.put(base, content(List.of("컴퓨터 관련 전공 학사 이상"), List.of("결제 연동 경험"))), 200);
        expect(hr.put(base + "/criteria", Map.of("lines", List.of(first, second))), 200);

        expect(hr.put(base + "/stages",
                Map.of("stages", List.of(Map.of("name", "서류 전형", "type", "DOCUMENT")))), 200);
        expect(hr.post(base + "/publish", period()), 200);

        // 게시하면 잠긴다
        JsonNode locked = json(expect(hr.get(base + "/criteria"), 200));
        assertThat(locked.path("locked").asBoolean()).isTrue();
        assertThat(json(expect(hr.put(base + "/criteria", Map.of("lines", List.of(first, second))), 409))
                .path("code").asString()).isEqualTo("RECRUITMENT_LOCKED");
        assertThat(json(expect(hr.post(base + "/criteria/draft", null), 200)).path("locked").asBoolean()).isTrue();

        ScreeningRubric rubric = postings.screeningRubric(hr.companyId(), UUID.fromString(recruitmentId));
        assertThat(rubric.criteria()).extracting(ScreeningRubric.Criterion::criterionType)
                .containsExactly(ScreeningRubric.CriterionType.CONDITION, ScreeningRubric.CriterionType.COMPOSITE);
        assertThat(rubric.criteria().get(0).evaluationRules().met()).isEqualTo("학사 이상 졸업이 적혀 있다");
        assertThat(rubric.criteria().get(1).evaluationRules().partial()).isEqualTo("둘 가운데 하나만 했다");
    }
}
