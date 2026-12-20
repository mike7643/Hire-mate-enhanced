package com.hiremate.auth;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

/** HR이 기업 설정에서 같은 기업의 HR 담당자 계정을 만들고, 그 계정으로 같은 공고를 본다. */
class HrAccountTests extends IntegrationTest {

    private static final String PATH = "/api/companies/me/hr-members";

    @Test
    @DisplayName("HR이 만든 담당자 계정은 같은 기업의 HR로 로그인해 같은 공고를 보고, 다른 기업은 보지 못한다")
    void createsHrAccountsThatShareTheCompany() throws Exception {
        TestApi hr = newHr();
        String email = "lee-" + UUID.randomUUID() + "@example.com";
        // 가입한 본인이 첫 담당자다
        assertThat(json(expect(hr.get(PATH), 200))).hasSize(1);

        JsonNode created = json(expect(hr.post(PATH,
                Map.of("name", "이대리", "email", email, "password", INTERVIEWER_PASSWORD)), 201));
        assertThat(created.path("name").asString()).isEqualTo("이대리");
        assertThat(json(expect(hr.get(PATH), 200))).hasSize(2);
        assertThat(json(expect(hr.post(PATH, Map.of("name", "중복", "email", email.toUpperCase(),
                "password", INTERVIEWER_PASSWORD)), 409)).path("code").asString())
                .isEqualTo("EMAIL_ALREADY_EXISTS");
        expect(hr.post(PATH, Map.of("name", "짧은 비밀번호", "email", "short-" + UUID.randomUUID() + "@example.com",
                "password", "short-pass1")), 400);

        TestApi colleague = anonymous();
        colleague.login(email, INTERVIEWER_PASSWORD);
        JsonNode me = json(expect(colleague.get("/api/auth/me"), 200));
        assertThat(me.path("role").asString()).isEqualTo("HR");
        assertThat(me.path("companyId").asString()).isEqualTo(hr.companyId().toString());

        // 먼저 있던 담당자가 만든 공고를 새 담당자가 본다
        String recruitmentId = json(expect(hr.post("/api/recruitments", null), 201)).path("recruitmentId").asString();
        expect(colleague.get("/api/recruitments/" + recruitmentId + "/posting"), 200);
        assertThat(json(expect(colleague.get(PATH), 200))).hasSize(2);

        // 다른 기업의 HR은 이 기업의 담당자도 공고도 보지 못한다
        TestApi other = newHr();
        assertThat(json(expect(other.get(PATH), 200))).hasSize(1);
        expect(other.get("/api/recruitments/" + recruitmentId + "/posting"), 404);
    }

    @Test
    @DisplayName("면접관은 HR 담당자 계정을 보거나 만들 수 없고, 면접관 계정 목록에 HR 담당자가 섞이지 않는다")
    void interviewersCannotManageHrAccounts() throws Exception {
        TestApi hr = newHr();
        String email = "kim-" + UUID.randomUUID() + "@example.com";
        expect(hr.post("/api/companies/me/interviewers",
                Map.of("name", "김면접", "email", email, "password", INTERVIEWER_PASSWORD)), 201);
        TestApi interviewer = anonymous();
        interviewer.login(email, INTERVIEWER_PASSWORD);

        expect(interviewer.get(PATH), 403);
        expect(interviewer.post(PATH, Map.of("name", "몰래", "email", "x-" + UUID.randomUUID() + "@example.com",
                "password", INTERVIEWER_PASSWORD)), 403);
        assertThat(json(expect(hr.get(PATH), 200))).hasSize(1);
        assertThat(json(expect(hr.get("/api/companies/me/interviewers"), 200))).hasSize(1);
    }
}
