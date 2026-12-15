package com.hiremate.ai.infra;

import com.hiremate.ai.application.AiAgent;
import com.hiremate.ai.application.AiMode;
import com.hiremate.ai.application.ChatProgress;
import com.hiremate.ai.application.IntakeAgent;
import com.hiremate.ai.application.IntakeAnswer;
import com.hiremate.ai.application.IntakeInput;
import com.hiremate.ai.application.IntakePosting;
import com.hiremate.ai.application.IntakeTurnResult;
import com.hiremate.apply.IntakeReadRequest;
import com.hiremate.apply.IntakeReading;
import com.hiremate.apply.IntakeSlots;
import com.hiremate.job.JobQueue;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * ai 서버의 Intake Agent. 파일 읽기는 AI 워커의 지원자 전용 작업 스트림(intake/read)에 맡기고, 확인 대화는
 * /agents/intake/turn을 SSE로 부른다. 대화 요청 본문은 turn의 매개변수 이름(session, posting, slots, answers, input,
 * texts)을 키로 한다.
 */
@Component
@ConditionalOnAiMode(agent = AiAgent.INTAKE, mode = AiMode.REMOTE)
class RemoteIntakeAgent implements IntakeAgent {

    private final AiServerClient client;
    private final JobQueue jobs;

    RemoteIntakeAgent(AiServerClient client, JobQueue jobs) {
        this.client = client;
        this.jobs = jobs;
    }

    @Override
    public Reading read(IntakeReadRequest request) {
        return new Reading(jobs.enqueue(READ_JOB, request.readingId().toString(), request), null);
    }

    @Override
    public IntakeTurnResult turn(String session, IntakePosting posting, IntakeSlots slots, List<IntakeAnswer> answers,
            IntakeInput input, List<IntakeReading.FileText> texts, ChatProgress progress) {
        return client.stream(AiAgent.INTAKE, "turn", Map.of("session", session, "posting", posting, "slots", slots,
                "answers", answers, "input", input, "texts", texts), IntakeTurnResult.class, progress);
    }
}
