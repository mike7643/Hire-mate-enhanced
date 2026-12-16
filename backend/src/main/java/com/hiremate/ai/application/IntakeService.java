package com.hiremate.ai.application;

import com.hiremate.apply.ApplicationForm;
import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.IntakeContext;
import com.hiremate.apply.IntakeReading;
import com.hiremate.apply.IntakeSlots;
import com.hiremate.apply.OpenedReading;
import com.hiremate.global.ApiException;
import com.hiremate.posting.ApplicationTarget;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import tools.jackson.databind.json.JsonMapper;

/**
 * 지원서 2단계: 제출 전 파일 읽기와 AI 확인 대화. 읽기는 Intake Agent에 맡기고 결과는 지원 접수 모듈에 기록한다.
 * 확인 대화는 공고가 접수 중이거나 늦은 제출을 받는 동안에만 받는다. 지원서 제출은 지원자가 화면에서 한다.
 */
@Service
public class IntakeService {

    private static final Logger log = LoggerFactory.getLogger(IntakeService.class);
    // 화면이 보내는 칸과 답의 JSON 길이 상한. 지원서 칸 상한을 다 채워도 넘지 않는다
    private static final int MAX_STATE = 300_000;

    private final ApplicationReadingService readings;
    private final IntakeAgent agent;
    private final JsonMapper json;

    public IntakeService(ApplicationReadingService readings, IntakeAgent agent, JsonMapper json) {
        this.readings = readings;
        this.agent = agent;
        this.json = json;
    }

    /** 파일 읽기를 시작하고 읽기 ID를 돌려준다. 맡기지 못하면 읽기를 실패로 둔다(화면은 대화나 직접 입력으로 채우게 한다). */
    public UUID startReading(UUID postingId, ApplicationForm.Upload resume, ApplicationForm.Upload portfolio,
            ApplicationForm.Upload experience) {
        OpenedReading opened = readings.open(postingId, resume, portfolio, experience);
        if (opened.request() == null) {
            return opened.readingId();
        }
        try {
            IntakeAgent.Reading reading = agent.read(opened.request());
            if (reading.result() != null) {
                readings.complete(opened.readingId(), null, reading.result());
            } else {
                readings.queued(opened.readingId(), reading.jobId());
            }
        } catch (RuntimeException exception) {
            log.warn("Could not queue file reading {}", opened.readingId(), exception);
            readings.fail(opened.readingId(), null);
        }
        return opened.readingId();
    }

    /** 대화 한 번을 준비한다. 공고 범위와 입력을 스트림을 열기 전에 확인한다. */
    public Turn prepare(UUID postingId, String session, UUID readingId, IntakeSlots slots,
            List<IntakeAnswer> answers, IntakeInput.Kind kind, String text, List<Integer> choices,
            List<String> resolved) {
        IntakeContext context = readings.context(postingId, readingId);
        boolean missing = switch (kind) {
            case START -> false;
            case MESSAGE -> text == null || text.isBlank();
            case PICK -> choices == null || choices.isEmpty()
                    || choices.stream().anyMatch(choice -> choice == null || choice < 1);
            case DISMISS -> false;
        };
        if (missing || json.writeValueAsString(slots).length() + json.writeValueAsString(answers).length()
                > MAX_STATE) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Invalid intake input.");
        }
        IntakeInput input = switch (kind) {
            case START -> {
                Set<String> done = Set.copyOf(resolved == null ? List.of() : resolved);
                yield new IntakeInput(kind, null, null, context.doubts().stream()
                        .filter(doubt -> !done.contains(doubt.path("id").asString()))
                        .toList(), context.documents());
            }
            case MESSAGE -> new IntakeInput(kind, text.strip(), null, null, null);
            case PICK -> new IntakeInput(kind, null, List.copyOf(choices), null, null);
            case DISMISS -> new IntakeInput(kind, null, null, null, null);
        };
        ApplicationTarget target = context.target();
        return new Turn(session, new IntakePosting(target.postingId(), target.companyName(), target.postingTitle(),
                target.blind(), target.form()), slots, List.copyOf(answers), input, context.texts());
    }

    public IntakeTurnResult turn(Turn turn, ChatProgress progress) {
        return agent.turn(turn.session(), turn.posting(), turn.slots(), turn.answers(), turn.input(), turn.texts(),
                progress);
    }

    /**
     * 확인을 마친 대화 한 번의 요청.
     *
     * @param texts 읽기 기록의 쪽별 파일 글. 화면이 보내지 않고 backend가 이 공고의 읽기 기록에서 꺼낸다
     */
    public record Turn(String session, IntakePosting posting, IntakeSlots slots, List<IntakeAnswer> answers,
            IntakeInput input, List<IntakeReading.FileText> texts) {

        public Turn {
            texts = texts == null ? List.of() : List.copyOf(texts);
        }
    }
}
