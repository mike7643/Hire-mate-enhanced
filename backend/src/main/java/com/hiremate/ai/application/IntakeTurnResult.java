package com.hiremate.ai.application;

import java.util.List;

/**
 * 확인 대화 한 번의 결과.
 *
 * @param reply 패널에 보일 답
 * @param ops 이번에 칸과 회사 문항 답에 낸 변경. 화면이 적용하고 바뀐 값을 표시한다
 * @param question 지금 묻는 질문 카드. 없으면 null이다
 * @param remaining 아직 묻지 않은 질문 수(지금 묻는 것 제외)
 * @param resolved 이번에 답을 받아 끝난 물어볼 점 ID. 대화를 잃고 다시 시작할 때 빼고 넘긴다
 * @param sessionLost ai 서버가 대화를 잃었다. 화면은 남은 물어볼 점으로 START부터 다시 한다
 */
public record IntakeTurnResult(String reply, List<IntakeOp> ops, IntakeQuestion question, int remaining,
        List<String> resolved, boolean sessionLost) {

    public IntakeTurnResult {
        ops = ops == null ? List.of() : List.copyOf(ops);
        resolved = resolved == null ? List.of() : List.copyOf(resolved);
    }

    /**
     * 질문 카드. 번호(1부터)로 고르거나, free면 직접 입력으로 답한다.
     *
     * @param quote 질문의 근거가 된 파일 글. 없으면 null이다
     * @param targets 질문이 가리키는 카드 · 칸 · 줄 참조(c1, c1.end, c1.l3). 화면이 테두리로 표시한다
     * @param index 지금 몇 번째 질문인지(1부터). 대화 중에 생긴 질문이면 0이다
     * @param total 이번 대화에서 물을 질문 수. 대화 중에 생긴 질문이면 0이다
     * @param edits 수정안 카드의 수정안. 번호(1부터)는 목록 순서이고 PICK의 choices로 고른다. 수정안 카드가 아니면 빈 목록이다
     */
    public record IntakeQuestion(String id, String text, Quote quote, List<String> options, boolean free,
            boolean multiple, List<String> targets, int index, int total, List<Edit> edits) {

        public IntakeQuestion {
            edits = edits == null ? List.of() : List.copyOf(edits);
        }
    }

    /**
     * 수정안 하나. 지원자가 고르기 전에는 칸에 넣지 않는다.
     *
     * @param place 어디인지 지원자가 읽을 글(예: 다온커머스 경력의 한 일)
     * @param before 지금 글에서 고칠 부분
     * @param after 고친 글
     * @param target 고칠 칸 참조(c1.l3, c1.role, c1.skills, answers.q1)
     */
    public record Edit(String id, String place, String before, String after, String target) {
    }

    /** label은 "이력서 2쪽"처럼 어디서 읽었는지다. */
    public record Quote(String label, String text) {
    }
}
