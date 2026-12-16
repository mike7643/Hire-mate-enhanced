package com.hiremate.ai.application;

import com.hiremate.apply.IntakeSlots;

/**
 * 확인 대화가 칸에 낸 변경 하나. 화면이 지금 칸 값에 적용한다. 대화가 도는 동안 지원자가 직접 고친 다른 값은 그대로 남는다.
 * ai 서버가 꺼진 칸, 없는 카드나 줄, 형식이 틀린 기간, 길이 상한을 넘는 값을 걸러 낸 뒤에 보낸다.
 *
 * <p>op마다 쓰는 필드:
 * set(card, field, value: null이면 비움), setCurrent(card, current),
 * addCard(career, project, education, activity, award, certificate, language 중 하나), removeCard(card),
 * setLine(card, line, text),
 * addLine(card, line: 새 줄 ID, text), removeLine(card, line),
 * moveLine(card: 지금 카드, line, to: 옮길 카드), addSkill, removeSkill(card, skill),
 * setAnswer(questionId, text: 빈 글이면 답을 비움).
 *
 * <p>index는 addCard, addLine, addSkill, moveLine이 들어갈 자리(0부터)다. null이거나 길이를 넘으면 맨 뒤다.
 */
public record IntakeOp(String op, String card, String field, String value, Boolean current, String line,
        String text, String to, String skill, String questionId, Integer index, IntakeSlots.Career career,
        IntakeSlots.Project project, IntakeSlots.Education education, IntakeSlots.Activity activity,
        IntakeSlots.Award award, IntakeSlots.Certificate certificate, IntakeSlots.Language language) {
}
