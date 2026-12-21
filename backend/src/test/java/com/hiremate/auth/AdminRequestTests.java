package com.hiremate.auth;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;

/** [관리자에게 확인 요청]은 누가, 언제, 어느 화면에서, 무슨 오류로 눌렀는지 admin_requests에 한 줄 저장한다. */
class AdminRequestTests extends IntegrationTest {

    private static final String HR_PATH = "/api/companies/me/admin-requests";
    private static final String INTERVIEWER_PATH = "/api/interviewer/admin-requests";
    private static final String PAGE = "/hr/recruitments/7d1c/stages/42aa";

    @Autowired
    private JdbcTemplate jdbc;

    @Test
    @DisplayName("HR이 요청하면 한 줄이 저장되고, 다시 누르면 한 줄이 더 쌓인다")
    void savesHrRequests() throws Exception {
        TestApi hr = newHr();
        Instant before = Instant.now();

        expect(hr.post(HR_PATH, Map.of("page", PAGE, "errorCode", "AI_UNAVAILABLE",
                "message", "AI 응답을 받지 못했어요.")), 204);

        Map<String, Object> row = rows(hr).getFirst();
        assertThat(row.get("company_id")).isEqualTo(hr.companyId());
        assertThat(row.get("member_role")).isEqualTo("HR");
        assertThat(row.get("page")).isEqualTo(PAGE);
        assertThat(row.get("error_code")).isEqualTo("AI_UNAVAILABLE");
        assertThat(row.get("message")).isEqualTo("AI 응답을 받지 못했어요.");
        assertThat(jdbc.queryForObject("SELECT created_at FROM admin_requests WHERE member_id = ?",
                OffsetDateTime.class, hr.memberId()).toInstant())
                .isBetween(before.minus(Duration.ofSeconds(1)), Instant.now().plus(Duration.ofSeconds(1)));

        // 오류 없이 누른 자리(분석 실패 표시 등)는 화면 경로만 남는다
        Map<String, Object> bare = new HashMap<>();
        bare.put("page", PAGE);
        bare.put("errorCode", null);
        bare.put("message", " ");
        expect(hr.post(HR_PATH, bare), 204);

        List<Map<String, Object>> saved = rows(hr);
        assertThat(saved).hasSize(2);
        assertThat(saved.getLast().get("error_code")).isNull();
        assertThat(saved.getLast().get("message")).isNull();
    }

    @Test
    @DisplayName("면접관은 면접관 경로로 요청하고, 서로의 경로는 쓰지 못한다")
    void savesInterviewerRequests() throws Exception {
        TestApi hr = newHr();
        TestApi interviewer = newInterviewer(hr, "김면접");

        expect(interviewer.post(INTERVIEWER_PATH, Map.of("page", "/interviewer/stages/42aa",
                "errorCode", "INTERNAL_ERROR", "message", "서버에서 오류가 났어요.")), 204);

        List<Map<String, Object>> saved = rows(interviewer);
        assertThat(saved).hasSize(1);
        assertThat(saved.getFirst().get("company_id")).isEqualTo(hr.companyId());
        assertThat(saved.getFirst().get("member_role")).isEqualTo("INTERVIEWER");
        assertThat(saved.getFirst().get("page")).isEqualTo("/interviewer/stages/42aa");

        expect(interviewer.post(HR_PATH, Map.of("page", PAGE)), 403);
        expect(hr.post(INTERVIEWER_PATH, Map.of("page", PAGE)), 403);
        assertThat(rows(interviewer)).hasSize(1);
        assertThat(rows(hr)).isEmpty();
    }

    @Test
    @DisplayName("로그인하지 않으면 401이고 저장하지 않는다")
    void requiresLogin() throws Exception {
        String page = "/hr/" + UUID.randomUUID();

        for (String path : List.of(HR_PATH, INTERVIEWER_PATH)) {
            assertThat(json(expect(anonymous().post(path, Map.of("page", page)), 401)).path("code").asString())
                    .isEqualTo("UNAUTHENTICATED");
        }

        assertThat(jdbc.queryForObject("SELECT count(*) FROM admin_requests WHERE page = ?", Long.class, page))
                .isZero();
    }

    @Test
    @DisplayName("화면 경로가 없거나 글이 상한보다 길면 400이고, 상한까지는 저장한다")
    void limitsTextLength() throws Exception {
        TestApi hr = newHr();

        expect(hr.post(HR_PATH, Map.of("page", " ")), 400);
        expect(hr.post(HR_PATH, Map.of("errorCode", "AI_UNAVAILABLE")), 400);
        expect(hr.post(HR_PATH, Map.of("page", "/".repeat(301))), 400);
        expect(hr.post(HR_PATH, Map.of("page", PAGE, "errorCode", "E".repeat(51))), 400);
        expect(hr.post(HR_PATH, Map.of("page", PAGE, "message", "가".repeat(501))), 400);
        assertThat(rows(hr)).isEmpty();

        expect(hr.post(HR_PATH, Map.of("page", "/".repeat(300), "errorCode", "E".repeat(50),
                "message", "가".repeat(500))), 204);
        assertThat(rows(hr)).hasSize(1);
    }

    private List<Map<String, Object>> rows(TestApi member) {
        return jdbc.queryForList("SELECT * FROM admin_requests WHERE member_id = ? ORDER BY created_at",
                member.memberId());
    }
}
