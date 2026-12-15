package com.hiremate.ai;

import static com.hiremate.TestApi.done;
import static com.hiremate.TestApi.expect;
import static com.hiremate.TestApi.json;
import static com.hiremate.TestFixtures.applicationForm;
import static com.hiremate.TestFixtures.pdf;
import static com.hiremate.TestFixtures.publishWithForm;
import static com.hiremate.TestFixtures.question;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.hiremate.IntegrationTest;
import com.hiremate.TestApi.FilePart;
import com.hiremate.TestFixtures.Posting;
import com.hiremate.ai.application.IntakeAgent;
import com.hiremate.ai.application.IntakeInput;
import com.hiremate.ai.application.IntakePosting;
import com.hiremate.ai.application.IntakeTurnResult;
import com.hiremate.apply.IntakeReadRequest;
import com.hiremate.apply.IntakeReading;
import com.hiremate.apply.IntakeSlots;
import com.hiremate.posting.DocumentType;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 지원서 2단계의 파일 읽기 시작과 확인 대화 중계. Intake Agent는 가짜다. */
class IntakeTests extends IntegrationTest {

    private static final IntakeReading.FileText STORED = new IntakeReading.FileText(DocumentType.PORTFOLIO,
            List.of(new IntakeReading.PageText(4, "커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.")));

    @MockitoBean
    private IntakeAgent agent;

    @Autowired
    private JdbcTemplate jdbc;

    @Autowired
    private JsonMapper json;

    @Test
    @DisplayName("확인 대화를 시작하면 공고 문맥과 아직 답하지 않은 물어볼 점, 읽은 파일을 Agent에 넘기고 결과를 done으로 보낸다")
    void startPassesPostingAndUnresolvedDoubts() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("OPTIONAL", question("q1", "지원 동기", 500)),
                false);
        when(agent.read(any())).thenReturn(new IntakeAgent.Reading(null, new IntakeReading(
                List.of(new IntakeReading.ReadDocument(DocumentType.RESUME, 1, true)), IntakeSlots.empty(),
                List.of(json.readTree("{\"id\":\"d1\"}"), json.readTree("{\"id\":\"d2\"}")), List.of())));
        when(agent.turn(any(), any(), any(), anyList(), any(), anyList(), any())).thenReturn(new IntakeTurnResult(
                "이력서 1쪽을 읽고 왼쪽처럼 정리했어요.", List.of(), null, 0, List.of(), false));
        byte[] resume = pdf("Resume Java");
        UUID readingId = UUID.fromString(json(expect(anonymous().multipart(base(posting) + "/readings",
                Map.of("resume", new FilePart("이력서.pdf", "application/pdf", resume))), 202))
                .path("readingId").asString());

        JsonNode result = done(expect(anonymous().post(base(posting) + "/intake/turn", Map.of("session", "s1",
                "readingId", readingId.toString(), "slots", Map.of(), "answers", List.of(),
                "input", Map.of("kind", "START", "resolved", List.of("d1")))), 200));

        assertThat(result.path("reply").asString()).isEqualTo("이력서 1쪽을 읽고 왼쪽처럼 정리했어요.");
        ArgumentCaptor<IntakePosting> postingArg = ArgumentCaptor.forClass(IntakePosting.class);
        ArgumentCaptor<IntakeInput> input = ArgumentCaptor.forClass(IntakeInput.class);
        verify(agent).turn(eq("s1"), postingArg.capture(), any(), anyList(), input.capture(), anyList(), any());
        assertThat(postingArg.getValue().postingId()).isEqualTo(UUID.fromString(posting.postingId()));
        assertThat(postingArg.getValue().form().questions()).hasSize(1);
        assertThat(input.getValue().kind()).isEqualTo(IntakeInput.Kind.START);
        assertThat(input.getValue().doubts()).extracting(doubt -> doubt.path("id").asString())
                .containsExactly("d2");
        assertThat(input.getValue().documents()).hasSize(1);
        ArgumentCaptor<IntakeReadRequest> read = ArgumentCaptor.forClass(IntakeReadRequest.class);
        verify(agent).read(read.capture());
        assertThat(read.getValue().documents()).extracting(IntakeReadRequest.File::type)
                .containsExactly(DocumentType.RESUME);
        assertThat(read.getValue().documents().getFirst().content()).isEqualTo(resume);
    }

    @Test
    @DisplayName("대화 턴마다 읽기 기록의 파일 글을 Agent에 넘기고, 화면이 보낸 파일 글은 쓰지 않는다")
    void passesStoredFileTextsEveryTurn() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("OPTIONAL", question("q1", "지원 동기", 500)),
                false);
        when(agent.read(any())).thenReturn(new IntakeAgent.Reading(null, new IntakeReading(
                List.of(new IntakeReading.ReadDocument(DocumentType.PORTFOLIO, 1, true)), IntakeSlots.empty(),
                List.of(), List.of(STORED))));
        when(agent.turn(any(), any(), any(), anyList(), any(), anyList(), any())).thenReturn(new IntakeTurnResult(
                "찾아볼게요.", List.of(), null, 0, List.of(), false));
        String readingId = readPortfolio(posting);
        String path = base(posting) + "/intake/turn";
        Map<String, Object> first = new HashMap<>(turn(Map.of("kind", "MESSAGE", "text", "장애 해결한 부분 다시 찾아 줘")));
        first.put("readingId", readingId);
        first.put("texts", List.of(Map.of("type", "RESUME", "pages", List.of(Map.of("number", 1, "text",
                "화면이 지어낸 글")))));
        Map<String, Object> second = new HashMap<>(turn(Map.of("kind", "PICK", "choices", List.of(1))));
        second.put("readingId", readingId);

        done(expect(anonymous().post(path, first), 200));
        done(expect(anonymous().post(path, second), 200));

        ArgumentCaptor<List<IntakeReading.FileText>> texts = ArgumentCaptor.captor();
        verify(agent, times(2)).turn(eq("s1"), any(), any(), anyList(), any(), texts.capture(), any());
        assertThat(texts.getAllValues()).containsExactly(List.of(STORED), List.of(STORED));
    }

    @Test
    @DisplayName("다른 공고의 읽기 ID로 대화하면 그 읽기의 파일 글과 물어볼 점을 넘기지 않는다")
    void ignoresReadingOfOtherPosting() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("OPTIONAL", question("q1", "지원 동기", 500)),
                false);
        Posting other = publishWithForm(newHr(), applicationForm("OPTIONAL", question("q1", "지원 동기", 500)),
                false);
        when(agent.read(any())).thenReturn(new IntakeAgent.Reading(null, new IntakeReading(
                List.of(new IntakeReading.ReadDocument(DocumentType.PORTFOLIO, 1, true)), IntakeSlots.empty(),
                List.of(json.readTree("{\"id\":\"d1\"}")), List.of(STORED))));
        when(agent.turn(any(), any(), any(), anyList(), any(), anyList(), any())).thenReturn(new IntakeTurnResult(
                "시작해요.", List.of(), null, 0, List.of(), false));
        String readingId = readPortfolio(posting);
        Map<String, Object> body = new HashMap<>(turn(Map.of("kind", "START")));
        body.put("readingId", readingId);

        done(expect(anonymous().post(base(other) + "/intake/turn", body), 200));

        ArgumentCaptor<List<IntakeReading.FileText>> texts = ArgumentCaptor.captor();
        ArgumentCaptor<IntakeInput> input = ArgumentCaptor.forClass(IntakeInput.class);
        verify(agent).turn(eq("s1"), any(), any(), anyList(), input.capture(), texts.capture(), any());
        assertThat(texts.getValue()).isEmpty();
        assertThat(input.getValue().doubts()).isEmpty();
    }

    @Test
    @DisplayName("파일 없이 쓰는 지원서도 대화를 시작할 수 있고, 글 없는 메시지나 번호 없는 고르기는 스트림을 열기 전에 거절한다")
    void validatesTurnInput() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("NONE", question("q1", "지원 동기", 500)), false);
        when(agent.turn(any(), any(), any(), anyList(), any(), anyList(), any())).thenReturn(new IntakeTurnResult(
                "말씀해 주시면 칸에 넣어 드릴게요.", List.of(), null, 0, List.of(), false));
        String path = base(posting) + "/intake/turn";

        done(expect(anonymous().post(path, turn(Map.of("kind", "START"))), 200));
        expect(anonymous().post(path, turn(Map.of("kind", "MESSAGE", "text", " "))), 400);
        expect(anonymous().post(path, turn(Map.of("kind", "PICK", "choices", List.of()))), 400);
        expect(anonymous().post(path, Map.of("session", "s1", "slots", Map.of(), "answers", List.of())), 400);
    }

    @Test
    @DisplayName("수정안 카드의 모두 수정은 번호 여럿을 고르기로, 그만 볼게요는 글 없이 닫기로 넘긴다")
    void passesEditPicksAndDismiss() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("NONE", question("q1", "지원 동기", 500)), false);
        when(agent.turn(any(), any(), any(), anyList(), any(), anyList(), any())).thenReturn(new IntakeTurnResult(
                "고쳤어요.", List.of(), null, 0, List.of(), false));
        String path = base(posting) + "/intake/turn";

        done(expect(anonymous().post(path, turn(Map.of("kind", "PICK", "choices", List.of(1, 2, 3)))), 200));
        done(expect(anonymous().post(path, turn(Map.of("kind", "DISMISS"))), 200));

        ArgumentCaptor<IntakeInput> input = ArgumentCaptor.forClass(IntakeInput.class);
        verify(agent, times(2)).turn(eq("s1"), any(), any(), anyList(), input.capture(), anyList(), any());
        assertThat(input.getAllValues().getFirst().choices()).containsExactly(1, 2, 3);
        IntakeInput dismiss = input.getAllValues().get(1);
        assertThat(dismiss.kind()).isEqualTo(IntakeInput.Kind.DISMISS);
        assertThat(dismiss.text()).isNull();
        assertThat(dismiss.choices()).isNull();
        assertThat(dismiss.doubts()).isNull();
    }

    @Test
    @DisplayName("0이나 빈 번호를 고르면 스트림을 열기 전에 거절한다")
    void rejectsInvalidChoices() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("NONE", question("q1", "지원 동기", 500)), false);
        String path = base(posting) + "/intake/turn";
        List<Integer> blank = new ArrayList<>();
        blank.add(null);

        expect(anonymous().post(path, turn(Map.of("kind", "PICK", "choices", List.of(0)))), 400);
        expect(anonymous().post(path, turn(Map.of("kind", "PICK", "choices", blank))), 400);
        verify(agent, never()).turn(any(), any(), any(), anyList(), any(), anyList(), any());
    }

    @Test
    @DisplayName("마감한 공고는 늦은 제출을 받는 읽기가 없으면 대화를 받지 않는다")
    void rejectsTurnAfterCloseWithoutGrace() throws Exception {
        Posting posting = publishWithForm(newHr(), applicationForm("OPTIONAL", question("q1", "지원 동기", 500)),
                false);
        Instant close = Instant.now().minus(Duration.ofMinutes(10));
        jdbc.update("update job_postings set open_at = ?, close_at = ? where id = ?",
                Timestamp.from(close.minus(Duration.ofDays(3))), Timestamp.from(close),
                UUID.fromString(posting.postingId()));

        JsonNode error = json(expect(anonymous().post(base(posting) + "/intake/turn",
                turn(Map.of("kind", "START"))), 409));

        assertThat(error.path("code").asString()).isEqualTo("POSTING_NOT_OPEN");
    }

    private String readPortfolio(Posting posting) throws Exception {
        return json(expect(anonymous().multipart(base(posting) + "/readings", Map.of("portfolio",
                new FilePart("포트폴리오.pdf", "application/pdf", pdf("Portfolio Kafka")))), 202))
                .path("readingId").asString();
    }

    private static Map<String, Object> turn(Map<String, Object> input) {
        return Map.of("session", "s1", "slots", Map.of(), "answers", List.of(), "input", input);
    }

    private static String base(Posting posting) {
        return "/api/public/postings/" + posting.postingId();
    }
}
