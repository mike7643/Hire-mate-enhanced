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
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * 개발용 Intake Agent. ai 서버 없이 화면 흐름을 볼 수 있게 파일은 읽은 것으로 하고 칸은 비워 둔다.
 * 확인 대화는 칸을 바꾸지 않고 정해진 답만 한다.
 */
@Component
@ConditionalOnAiMode(agent = AiAgent.INTAKE, mode = AiMode.STUB)
class StubIntakeAgent implements IntakeAgent {

    @Override
    public Reading read(IntakeReadRequest request) {
        return new Reading(null, new IntakeReading(request.documents().stream()
                .map(file -> new IntakeReading.ReadDocument(file.type(), file.pages().size(), true))
                .toList(), IntakeSlots.empty(), List.of(), List.of()));
    }

    @Override
    public IntakeTurnResult turn(String session, IntakePosting posting, IntakeSlots slots, List<IntakeAnswer> answers,
            IntakeInput input, List<IntakeReading.FileText> texts, ChatProgress progress) {
        String reply = input.kind() == IntakeInput.Kind.START
                ? "경력, 프로젝트, 학력, 자격을 왼쪽 칸에 채워 주세요."
                : "개발용 응답이라 칸을 바꾸지 않았어요. 왼쪽에서 직접 고쳐 주세요.";
        return new IntakeTurnResult(reply, List.of(), null, 0, List.of(), false);
    }
}
