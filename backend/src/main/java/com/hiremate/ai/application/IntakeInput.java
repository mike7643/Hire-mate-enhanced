package com.hiremate.ai.application;

import com.hiremate.apply.IntakeReading;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * 확인 대화 한 번의 입력. START는 패널을 열 때(읽기가 끝났거나 파일 없이 시작할 때)와 대화를 잃고 다시 시작할 때,
 * MESSAGE는 지원자가 쓴 글, PICK은 질문 카드에서 고른 번호, DISMISS는 수정안 카드의 [그만 볼게요]다.
 *
 * @param text MESSAGE의 글. 질문 카드의 직접 입력도 MESSAGE다
 * @param choices PICK에서 고른 선택지 번호(1부터). 수정안 카드면 고른 수정안 번호이고 [모두 수정]은 모든 번호다
 * @param doubts START에서만. 읽기에서 찾은 물어볼 점 중 아직 답하지 않은 것
 * @param documents START에서만. 읽은 파일
 */
public record IntakeInput(Kind kind, String text, List<Integer> choices, List<JsonNode> doubts,
        List<IntakeReading.ReadDocument> documents) {

    public enum Kind {
        START, MESSAGE, PICK, DISMISS
    }
}
