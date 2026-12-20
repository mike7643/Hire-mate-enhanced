package com.hiremate.notice;

import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi;
import com.hiremate.TestFixtures;
import com.hiremate.TestMailConfiguration;
import com.hiremate.apply.AnalysisStatus;
import com.hiremate.apply.ApplicantInfo;
import com.hiremate.apply.ApplicationService;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestPropertySource;
import tools.jackson.databind.JsonNode;

/** 안내 발송이 요청 뒤에서 이어지고, 멈춘 발송을 이어서 보내는지 본다. 요청이 기다리는 시간을 짧게 둔다. */
@TestPropertySource(properties = "hiremate.notice.send-wait=200ms")
class NoticeSendingTests extends IntegrationTest {

    @Autowired
    private ApplicationService applications;

    @Autowired
    private TestMailConfiguration.RecordingMailClient mail;

    @Autowired
    private NoticeSending sending;

    @Autowired
    private JdbcTemplate jdbc;

    @AfterEach
    void fastMailAgain() {
        mail.delayMs = 0;
    }

    @Test
    @DisplayName("메일이 느리면 요청은 보내는 중으로 돌아오고, 발송은 뒤에서 끝난다")
    void sendingContinuesBehindTheRequest() throws Exception {
        Confirmed stage = confirmedWithTwoFailed();
        mail.delayMs = 500;

        JsonNode started = json(expect(stage.hr().post(stage.path() + "/notices/FAIL/send", null), 200));
        assertThat(started.path("status").asString()).isEqualTo("SENDING");
        // 보내는 중에 한 번 더 눌러도 발송이 하나 더 시작되지 않는다
        JsonNode again = json(expect(stage.hr().post(stage.path() + "/notices/FAIL/send", null), 200));
        assertThat(again.path("status").asString()).isEqualTo("SENDING");
        expect(stage.hr().put(stage.path() + "/notices/FAIL", Map.of("subject", "x", "greeting", "",
                "content", "x", "closing", "")), 409);

        JsonNode sent = awaitNotSending(stage, "FAIL");
        assertThat(sent.path("status").asString()).isEqualTo("SENT");
        assertThat(sent.path("sentCount").asInt()).isEqualTo(2);
        for (String email : stage.failedEmails()) {
            assertThat(resultMails(email)).hasSize(1);
        }
    }

    @Test
    @DisplayName("멈춘 발송은 이어서 보내고, 이미 받은 지원자에게 다시 보내지 않는다")
    void stoppedSendingResumesWithoutResending() throws Exception {
        Confirmed stage = confirmedWithTwoFailed();
        UUID noticeId = UUID.fromString(json(expect(stage.hr().get(stage.path() + "/notices"), 200)).get(1)
                .path("noticeId").asString());
        ApplicantInfo received = stage.failed().get(0);
        // 한 명에게 보낸 뒤 서버가 꺼진 상태: 보내는 중이고, 결과를 저장한 지 오래됐다
        Instant longAgo = Instant.now().minus(NoticeSending.STALE).minus(Duration.ofMinutes(1));
        jdbc.update("INSERT INTO notice_deliveries (id, notice_id, application_id, email, status, sent_at)"
                + " VALUES (?, ?, ?, ?, 'SENT', ?)", UUID.randomUUID(), noticeId, received.applicationId(),
                received.email(), Timestamp.from(longAgo));
        jdbc.update("UPDATE notices SET status = 'SENDING', sent_count = 1, sent_by = ?, updated_at = ? WHERE id = ?",
                stage.hr().memberId(), Timestamp.from(longAgo), noticeId);

        sending.recover();

        JsonNode sent = awaitNotSending(stage, "FAIL");
        assertThat(sent.path("status").asString()).isEqualTo("SENT");
        assertThat(sent.path("sentCount").asInt()).isEqualTo(2);
        assertThat(resultMails(received.email())).isEmpty();
        assertThat(resultMails(stage.failed().get(1).email())).hasSize(1);
    }

    @Test
    @DisplayName("결과를 저장한 지 얼마 안 된 발송은 이어서 보내지 않는다")
    void liveSendingIsNotResumed() throws Exception {
        Confirmed stage = confirmedWithTwoFailed();
        UUID noticeId = UUID.fromString(json(expect(stage.hr().get(stage.path() + "/notices"), 200)).get(1)
                .path("noticeId").asString());
        jdbc.update("UPDATE notices SET status = 'SENDING', sent_by = ?, updated_at = ? WHERE id = ?",
                stage.hr().memberId(), Timestamp.from(Instant.now()), noticeId);

        sending.recover();
        Thread.sleep(300);

        assertThat(json(expect(stage.hr().get(stage.path() + "/notices"), 200)).get(1).path("status").asString())
                .isEqualTo("SENDING");
        for (String email : stage.failedEmails()) {
            assertThat(resultMails(email)).isEmpty();
        }
    }

    /** 지원자 세 명 가운데 한 명만 합격으로 확정하고 안내 초안을 쓴 서류 전형. 불합격 안내를 받을 사람이 두 명이다. */
    private Confirmed confirmedWithTwoFailed() throws Exception {
        TestApi hr = newHr();
        TestFixtures.Posting posting = TestFixtures.publish(hr, false, "전형은 서류, 1차 면접 순으로 해줘");
        for (int i = 0; i < 3; i++) {
            expect(anonymous().multipart(posting.applyPath(),
                    TestFixtures.form("applicant-" + UUID.randomUUID() + "@example.com", false)), 201);
        }
        UUID recruitmentId = UUID.fromString(posting.recruitmentId());
        List<ApplicantInfo> applicants = awaitAnalyzed(hr.companyId(), recruitmentId, 3);
        String path = "/api/stages/" + json(expect(hr.post("/api/recruitments/" + recruitmentId
                + "/posting/close", null), 200)).path("stages").get(0).path("id").asString();
        expect(hr.post(path + "/decisions", Map.of("applicationIds",
                List.of(applicants.get(0).applicationId().toString()), "decision", "PASS")), 204);
        expect(hr.post(path + "/confirm", null), 200);
        expect(hr.post(path + "/notices/prepare", null), 200);
        return new Confirmed(hr, path, applicants.subList(1, 3));
    }

    private List<ApplicantInfo> awaitAnalyzed(UUID companyId, UUID recruitmentId, int count)
            throws InterruptedException {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (Instant.now().isBefore(deadline)) {
            List<ApplicantInfo> applicants = applications.applicants(companyId, recruitmentId);
            if (applicants.size() == count && applicants.stream()
                    .allMatch(applicant -> applicant.analysisStatus() == AnalysisStatus.DONE)) {
                return applicants;
            }
            Thread.sleep(50);
        }
        throw new AssertionError("Applications were not analyzed in time.");
    }

    /** 이 주소로 간 전형 결과 안내 메일. 지원 접수 확인 메일은 뺀다. */
    private List<String> resultMails(String email) {
        return mail.sent.stream().filter(message -> message.startsWith(email + "|") && message.contains("결과 안내|"))
                .toList();
    }

    private JsonNode awaitNotSending(Confirmed stage, String group) throws Exception {
        Instant deadline = Instant.now().plus(Duration.ofSeconds(10));
        while (Instant.now().isBefore(deadline)) {
            for (JsonNode notice : json(expect(stage.hr().get(stage.path() + "/notices"), 200))) {
                if (notice.path("group").asString().equals(group)
                        && !notice.path("status").asString().equals("SENDING")) {
                    return notice;
                }
            }
            Thread.sleep(100);
        }
        throw new AssertionError("The notice was still being sent.");
    }

    private record Confirmed(TestApi hr, String path, List<ApplicantInfo> failed) {

        List<String> failedEmails() {
            return failed.stream().map(ApplicantInfo::email).toList();
        }
    }
}
