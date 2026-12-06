package com.hiremate.posting;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class QuestionGuardTests {

    @Test
    @DisplayName("나이, 성별, 혼인 여부, 출신 지역, 신체 조건, 가족 · 재산을 묻는 문항을 막는다")
    void blocksPersonalAttributes() {
        assertThat(QuestionGuard.blockedTopic("결혼 여부를 적어 주세요")).contains("혼인 여부");
        assertThat(QuestionGuard.blockedTopic("부모님 직업은 무엇인가요?")).contains("가족 · 재산");
        assertThat(QuestionGuard.blockedTopic("키와 몸무게를 적어 주세요")).contains("신체 조건");
        assertThat(QuestionGuard.blockedTopic("나이가 어떻게 되나요?")).contains("나이");
        assertThat(QuestionGuard.blockedTopic("고향이 어디인가요?")).contains("출신 지역");
        assertThat(QuestionGuard.blockedTopic("성별을 알려 주세요")).contains("성별");
    }

    @Test
    @DisplayName("직무 문항은 막지 않는다. 장애 대응은 신체 조건이 아니다")
    void allowsJobQuestions() {
        assertThat(QuestionGuard.blockedTopic("장애 대응 주말 당번 근무가 가능한가요?")).isEmpty();
        assertThat(QuestionGuard.blockedTopic("가장 어려웠던 기술 문제와 해결 과정")).isEmpty();
        assertThat(QuestionGuard.blockedTopic("지원 동기")).isEmpty();
    }
}
