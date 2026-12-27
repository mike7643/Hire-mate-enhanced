package com.hiremate.screening.application;

import static com.hiremate.apply.CriterionMark.MET;
import static com.hiremate.apply.CriterionMark.NOT_MET;
import static com.hiremate.apply.CriterionMark.PARTIAL;
import static com.hiremate.apply.CriterionMark.UNKNOWN;
import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.apply.CriterionMark;
import com.hiremate.company.AreaLevels;
import com.hiremate.company.AreaWeights;
import com.hiremate.company.Importance;
import com.hiremate.company.ImportanceMarks;
import com.hiremate.posting.PostingEvaluation;
import com.hiremate.posting.ScreeningRubric;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class WeightedFitTests {

    @Test
    @DisplayName("같은 영역에서는 충족한 줄의 중요도만큼 커진다: 높음은 낮음의 세 배다")
    void weighsLinesByImportance() {
        WeightedFit fit = fit(new AreaWeights(0, 100, 0), List.of(), List.of("Kafka 운영", "오픈소스 기여"), List.of(),
                new ImportanceMarks(List.of("Kafka 운영"), List.of("오픈소스 기여")), ImportanceMarks.NONE);

        long high = fit.value(Map.of("P-01", MET, "P-02", NOT_MET), List.of());
        long low = fit.value(Map.of("P-01", NOT_MET, "P-02", MET), List.of());

        assertThat(low).isPositive();
        assertThat(high).isEqualTo(3 * low);
    }

    @Test
    @DisplayName("부분 충족은 충족의 절반이다: 같은 중요도의 부분 충족 두 줄은 충족 한 줄과 같은 값이다")
    void partialCountsAsHalfOfMet() {
        WeightedFit fit = fit(new AreaWeights(35, 30, 35), List.of("가", "나", "다"), List.of("라"), List.of("협업"),
                ImportanceMarks.NONE, ImportanceMarks.NONE);

        long met = fit.value(Map.of("Q-01", MET), List.of());
        long partial = fit.value(Map.of("Q-01", PARTIAL), List.of());

        assertThat(met).isGreaterThan(partial);
        assertThat(partial).isGreaterThan(fit.value(Map.of("Q-01", NOT_MET), List.of())).isPositive();
        assertThat(fit.value(Map.of("Q-01", UNKNOWN), List.of())).isZero();
        assertThat(2 * partial).isEqualTo(met);
        assertThat(fit.value(Map.of("Q-02", PARTIAL, "Q-03", PARTIAL), List.of())).isEqualTo(met);
    }

    @Test
    @DisplayName("통과와 순서 값은 다르다: 확인 필요는 통과지만 0이고, 미충족과 조건형의 부분 충족, 판정이 없는 것은 통과가 아니다")
    void unknownPassesWithoutCredit() {
        for (boolean condition : new boolean[] {true, false}) {
            assertThat(WeightedFit.passes(UNKNOWN, condition)).isTrue();
            assertThat(WeightedFit.credit(UNKNOWN, condition)).isZero();
            assertThat(WeightedFit.passes(MET, condition)).isTrue();
            assertThat(WeightedFit.passes(NOT_MET, condition)).isFalse();
            assertThat(WeightedFit.passes(null, condition)).isFalse();
        }
        assertThat(WeightedFit.passes(PARTIAL, false)).isTrue();
        assertThat(WeightedFit.passes(PARTIAL, true)).isFalse();
    }

    @Test
    @DisplayName("조건형(있다/없다) 줄의 부분 충족은 세지 않는다")
    void partialOfConditionIsNotCounted() {
        WeightedFit fit = WeightedFit.of(
                new PostingEvaluation(null, ImportanceMarks.NONE, ImportanceMarks.NONE, ImportanceMarks.NONE,
                        new AreaWeights(100, 0, 0)),
                List.of(criterion("Q-01", ScreeningRubric.Category.QUALIFICATION, "학사 이상",
                        ScreeningRubric.CriterionType.CONDITION)), List.of());

        assertThat(fit.value(Map.of("Q-01", MET), List.of())).isPositive();
        assertThat(fit.value(Map.of("Q-01", PARTIAL), List.of())).isZero();
    }

    @Test
    @DisplayName("줄 수가 많은 영역이 저절로 커지지 않는다: 영역을 모두 충족한 값은 비중만큼이다")
    void areaSizeDoesNotMatter() {
        List<String> many = List.of("가", "나", "다", "라", "마", "바", "사", "아");
        WeightedFit fit = fit(new AreaWeights(0, 50, 50), List.of(), many, List.of("협업"), ImportanceMarks.NONE,
                ImportanceMarks.NONE);
        Map<String, CriterionMark> all = new LinkedHashMap<>();
        for (int index = 1; index <= many.size(); index++) {
            all.put("P-0" + index, MET);
        }

        assertThat(fit.value(all, List.of())).isEqualTo(fit.value(Map.of(), List.of("협업")));
        // 지금 인재상에 없는 제목은 세지 않는다
        assertThat(fit.value(Map.of(), List.of("예전 인재상"))).isZero();
    }

    @Test
    @DisplayName("줄이 없는 영역과 비중이 0인 영역은 0이고 나머지 영역으로 선다")
    void emptyAreasCountAsZero() {
        WeightedFit empty = fit(new AreaWeights(50, 20, 30), List.of("Java"), List.of(), List.of(),
                ImportanceMarks.NONE, ImportanceMarks.NONE);
        assertThat(empty.value(Map.of("Q-01", MET), List.of())).isPositive();
        assertThat(empty.value(Map.of(), List.of())).isZero();

        WeightedFit off = fit(new AreaWeights(0, 0, 100), List.of("Java"), List.of("Kafka 운영"), List.of("협업"),
                ImportanceMarks.NONE, ImportanceMarks.NONE);
        assertThat(off.value(Map.of("Q-01", MET, "P-01", MET), List.of())).isZero();
    }

    @Test
    @DisplayName("비율이 나누어떨어지지 않아도 같은 무게를 충족했으면 같은 값이다")
    void equalFitsAreExactlyEqual() {
        WeightedFit fit = fit(new AreaWeights(35, 30, 35), List.of("가", "나", "다"), List.of(), List.of("라", "마", "바"),
                ImportanceMarks.NONE, ImportanceMarks.NONE);

        assertThat(fit.value(Map.of("Q-01", MET), List.of("라", "마")))
                .isEqualTo(fit.value(Map.of("Q-02", MET, "Q-03", MET), List.of("바")));
    }

    @Test
    @DisplayName("영역 단계는 높음 3, 보통 2, 낮음 1의 비로 센다")
    void weighsAreasByLevel() {
        List<ScreeningRubric.Criterion> criteria = new ArrayList<>();
        add(criteria, ScreeningRubric.Category.QUALIFICATION, "Q", List.of("Java", "SQL"));
        add(criteria, ScreeningRubric.Category.PREFERENCE, "P", List.of("Kafka 운영"));
        WeightedFit fit = WeightedFit.of(new PostingEvaluation(
                new AreaLevels(Importance.HIGH, Importance.LOW, Importance.NORMAL), ImportanceMarks.NONE,
                ImportanceMarks.NONE, ImportanceMarks.NONE, null), criteria, List.of("협업"));

        long low = fit.value(Map.of("P-01", MET), List.of());
        assertThat(low).isPositive();
        assertThat(fit.value(Map.of("Q-01", MET, "Q-02", MET), List.of())).isEqualTo(3 * low);
        assertThat(fit.value(Map.of(), List.of("협업"))).isEqualTo(2 * low);
    }

    private static WeightedFit fit(AreaWeights areas, List<String> qualifications, List<String> preferred,
            List<String> talents, ImportanceMarks preferredMarks, ImportanceMarks talentMarks) {
        List<ScreeningRubric.Criterion> criteria = new ArrayList<>();
        add(criteria, ScreeningRubric.Category.QUALIFICATION, "Q", qualifications);
        add(criteria, ScreeningRubric.Category.PREFERENCE, "P", preferred);
        return WeightedFit.of(new PostingEvaluation(null, ImportanceMarks.NONE, preferredMarks, talentMarks, areas),
                criteria, talents);
    }

    private static void add(List<ScreeningRubric.Criterion> criteria, ScreeningRubric.Category category,
            String prefix, List<String> texts) {
        for (int index = 0; index < texts.size(); index++) {
            criteria.add(criterion("%s-%02d".formatted(prefix, index + 1), category, texts.get(index),
                    ScreeningRubric.CriterionType.COMPOSITE));
        }
    }

    private static ScreeningRubric.Criterion criterion(String id, ScreeningRubric.Category category, String text,
            ScreeningRubric.CriterionType type) {
        return new ScreeningRubric.Criterion(id, category, text, false, type,
                new ScreeningRubric.EvaluationRules("", null, ""), List.of());
    }
}
