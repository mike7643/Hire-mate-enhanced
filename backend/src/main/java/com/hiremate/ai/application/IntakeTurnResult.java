package com.hiremate.ai.application;

import com.hiremate.apply.IntakeSlots;
import java.util.List;

/**
 * 확인 대화 한 번의 결과. 칸과 답은 고친 뒤의 전체이고, 화면은 그대로 바꿔 넣는다.
 *
 * @param reply 패널에 보일 답
 * @param question 지금 묻는 질문 카드. 없으면 null이다
 * @param remaining 아직 묻지 않은 질문 수(지금 묻는 것 제외)
 * @param resolved 이번에 답을 받아 끝난 물어볼 점 ID. 대화를 잃고 다시 시작할 때 빼고 넘긴다
 * @param changed 이번에 바뀐 카드 · 칸 · 줄 · 답 참조(c1, c1.end, c1.l3, c1.skills, answers.q1). 화면이 표시한다
 * @param sessionLost ai 서버가 대화를 잃었다. 화면은 남은 물어볼 점으로 START부터 다시 한다
 */
public record IntakeTurnResult(String reply, IntakeSlots slots, List<IntakeAnswer> answers,
        IntakeQuestion question, int remaining, List<String> resolved, List<String> changed, boolean sessionLost) {

    public IntakeTurnResult {
        answers = answers == null ? List.of() : List.copyOf(answers);
        resolved = resolved == null ? List.of() : List.copyOf(resolved);
        changed = changed == null ? List.of() : List.copyOf(changed);
    }

    /**
     * 질문 카드. 번호(1부터)로 고르거나, free면 직접 입력으로 답한다.
     *
     * @param quote 질문의 근거가 된 파일 글. 없으면 null이다
     * @param targets 질문이 가리키는 카드 · 칸 참조. 화면이 보라색으로 표시한다
     * @param index 지금 몇 번째 질문인지(1부터)
     * @param total 이번 대화에서 물을 질문 수
     */
    public record IntakeQuestion(String id, String text, Quote quote, List<String> options, boolean free,
            boolean multiple, List<String> targets, int index, int total) {
    }

    /** label은 "이력서 2쪽"처럼 어디서 읽었는지다. */
    public record Quote(String label, String text) {
    }
}
