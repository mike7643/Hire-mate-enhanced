package com.hiremate.posting;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class PostingRubricTests {

    private static final UUID COMPANY = UUID.randomUUID();
    private static final UUID RECRUITMENT = UUID.randomUUID();
    private static final ScreeningRubric.EvaluationRules RULES =
            new ScreeningRubric.EvaluationRules("직접 개발했다", null, "개발 기록이 없다");
    // 더미는 다른 공고의 번호(Q-01)에 중요 표시를 두었다. 이 번호와 표시는 쓰지 않아야 한다
    private static final ScreeningRubric DUMMY = new ScreeningRubric(COMPANY, RECRUITMENT, "v1", 3, List.of(
            new ScreeningRubric.Criterion("Q-01", ScreeningRubric.Category.QUALIFICATION, "Java 서버 개발 경력 3년 이상",
                    true, ScreeningRubric.CriterionType.CONDITION, RULES, List.of()),
            new ScreeningRubric.Criterion("Q-02", ScreeningRubric.Category.QUALIFICATION, "Python 개발 경험", false,
                    ScreeningRubric.CriterionType.COMPOSITE, RULES, List.of())));

    private static PostingContent content(List<String> qualifications, List<String> preferred) {
        return new PostingContent("AX 담당", "AI", "정규직", "경력 무관", "서울", "소개", List.of("AI 도입"), qualifications,
                preferred, List.of(), null, "", "", "", "");
    }

    @Test
    @DisplayName("항목은 공고 줄마다 공고 순서로 번호를 매기고, 필수 표시는 공고에서 '필수'로 표시한 줄이다")
    void criteriaFollowPostingLinesAndRequiredMarks() {
        PostingContent posting = content(List.of("SQL 데이터 분석 역량", "Python  개발 경험"), List.of("클라우드 배포 경험"));
        RequiredCriteria required = new RequiredCriteria(List.of("Python  개발 경험"), List.of("클라우드 배포 경험"));

        ScreeningRubric rubric = PostingRubric.of(DUMMY, posting, required, PostingCriteria.NONE);

        assertThat(rubric.criteria()).extracting(ScreeningRubric.Criterion::criterionId)
                .containsExactly("Q-01", "Q-02", "P-01");
        assertThat(rubric.criteria()).extracting(ScreeningRubric.Criterion::important)
                .containsExactly(false, true, true);
        // 더미의 Q-01(다른 공고 문장)에 붙은 중요 표시는 따라오지 않는다
        assertThat(rubric.criteria().getFirst().text()).isEqualTo("SQL 데이터 분석 역량");
    }

    @Test
    @DisplayName("같은 글의 더미 항목이 있으면 유형 · 판정 기준을 쓰고, 없으면 판정 기준을 비워 AI가 초안을 만들게 한다")
    void rulesComeFromTheDummyOnlyForTheSameText() {
        PostingContent posting = content(List.of("SQL 데이터 분석 역량", "Python 개발 경험"), List.of());

        ScreeningRubric rubric = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE, PostingCriteria.NONE);

        ScreeningRubric.Criterion unmatched = rubric.criteria().get(0);
        ScreeningRubric.Criterion matched = rubric.criteria().get(1);
        assertThat(unmatched.evaluationRules()).isEqualTo(PostingRubric.NO_RULES);
        assertThat(unmatched.criterionType()).isEqualTo(ScreeningRubric.CriterionType.SINGLE);
        assertThat(matched.evaluationRules()).isEqualTo(RULES);
        assertThat(matched.criterionType()).isEqualTo(ScreeningRubric.CriterionType.COMPOSITE);
        assertThat(rubric.hireCount()).isEqualTo(3);
    }

    @Test
    @DisplayName("필수 표시가 바뀌면 평가 기준 버전이 바뀌고, 공고에 없는 줄의 표시는 무시한다")
    void versionChangesWithRequiredMarks() {
        PostingContent posting = content(List.of("SQL 데이터 분석 역량"), List.of());

        String none = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE, PostingCriteria.NONE).criteriaVersion();
        String marked = PostingRubric.of(DUMMY, posting,
                new RequiredCriteria(List.of("SQL 데이터 분석 역량"), List.of()), PostingCriteria.NONE).criteriaVersion();
        String stale = PostingRubric.of(DUMMY, posting,
                new RequiredCriteria(List.of("지운 줄"), List.of()), PostingCriteria.NONE).criteriaVersion();

        assertThat(none).startsWith("v1+").isNotEqualTo(marked);
        assertThat(stale).isEqualTo(none);
    }

    private static PostingCriteria.Line line(String text, String met, boolean blocked, boolean confirmed) {
        return new PostingCriteria.Line(ScreeningRubric.Category.QUALIFICATION, text,
                ScreeningRubric.CriterionType.CONDITION, met, null, "기록이 없다", "", blocked, confirmed);
    }

    @Test
    @DisplayName("담당자가 확인한 기준이 더미보다 먼저다. 확인 전 초안과 막힌 줄은 판정 기준으로 쓰지 않는다")
    void confirmedCriteriaComeFirst() {
        PostingContent posting = content(List.of("Python 개발 경험", "SQL 데이터 분석 역량", "30세 이하"), List.of());
        PostingCriteria criteria = new PostingCriteria(List.of(line("Python  개발 경험", "직접 개발했다고 적혀 있다", false, true),
                line("SQL 데이터 분석 역량", "초안", false, false), line("30세 이하", "", true, true)));

        ScreeningRubric rubric = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE, criteria);

        ScreeningRubric.Criterion confirmed = rubric.criteria().get(0);
        assertThat(confirmed.criterionType()).isEqualTo(ScreeningRubric.CriterionType.CONDITION);
        assertThat(confirmed.evaluationRules().met()).isEqualTo("직접 개발했다고 적혀 있다");
        assertThat(rubric.criteria().get(1).evaluationRules()).isEqualTo(PostingRubric.NO_RULES);
        assertThat(rubric.criteria().get(2).evaluationRules()).isEqualTo(PostingRubric.NO_RULES);
    }

    @Test
    @DisplayName("확인한 기준이 바뀌면 평가 기준 버전이 바뀌고, 확인 전 초안은 버전을 바꾸지 않는다")
    void versionChangesWithConfirmedRules() {
        PostingContent posting = content(List.of("SQL 데이터 분석 역량"), List.of());

        String none = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE, PostingCriteria.NONE).criteriaVersion();
        String draft = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE,
                new PostingCriteria(List.of(line("SQL 데이터 분석 역량", "초안", false, false)))).criteriaVersion();
        String first = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE,
                new PostingCriteria(List.of(line("SQL 데이터 분석 역량", "분석했다", false, true)))).criteriaVersion();
        String second = PostingRubric.of(DUMMY, posting, RequiredCriteria.NONE,
                new PostingCriteria(List.of(line("SQL 데이터 분석 역량", "직접 분석했다", false, true)))).criteriaVersion();

        assertThat(draft).isEqualTo(none);
        assertThat(first).isNotEqualTo(none).isNotEqualTo(second);
    }
}
