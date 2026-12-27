package com.hiremate.screening.application;

import com.hiremate.apply.CriterionMark;
import com.hiremate.company.AreaWeights;
import com.hiremate.company.ImportanceMarks;
import com.hiremate.posting.PostingEvaluation;
import com.hiremate.posting.ScreeningRubric;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.ToIntFunction;
import java.util.stream.Collectors;

/**
 * 서류 전형 지원자를 세우는 값. 영역마다 충족한 줄의 중요도 합을 영역 전체의 중요도 합으로 나눈 뒤 영역 비중을 곱해 더한다.
 * 부분 충족한 줄은 중요도의 절반만 더한다.
 * 저장된 판정만 읽으므로 모델을 부르지 않고 같은 자료면 같은 값이다.
 *
 * <p>나눗셈을 하지 않고 세 영역의 중요도 합을 곱한 공통 분모로 맞춘 정수로 계산한다. 소수 오차로 같은 지원자의 순서가 갈리지 않는다.
 * 값의 크기에는 뜻이 없어 점수로 보여 주지 않는다.
 */
public final class WeightedFit {

    /** 충족 한 줄의 몫. 부분 충족은 이 값의 절반인 1이라 소수를 쓰지 않는다. */
    public static final int FULL = 2;

    private final Set<String> conditions;
    private final Area qualifications;
    private final Area preferred;
    private final Area talents;

    private WeightedFit(Set<String> conditions, Area qualifications, Area preferred, Area talents) {
        this.conditions = conditions;
        this.qualifications = qualifications;
        this.preferred = preferred;
        this.talents = talents;
    }

    /**
     * @param evaluation 게시할 때 고정한 비중과 중요도
     * @param talents 지금 회사의 인재상 제목. 게시한 뒤 생긴 제목은 보통으로 센다
     */
    public static WeightedFit of(PostingEvaluation evaluation, List<ScreeningRubric.Criterion> criteria,
            List<String> talents) {
        AreaWeights areas = evaluation.weights();
        Map<String, Integer> talentWeights = new LinkedHashMap<>();
        ImportanceMarks talentMarks = evaluation.talents() == null ? ImportanceMarks.NONE : evaluation.talents();
        talents.forEach(title -> talentWeights.put(title, talentMarks.of(title).weight()));
        return new WeightedFit(conditions(criteria),
                lines(areas.qualification(), ScreeningRubric.Category.QUALIFICATION, criteria,
                        evaluation.qualifications()),
                lines(areas.preference(), ScreeningRubric.Category.PREFERENCE, criteria, evaluation.preferred()),
                new Area(areas.talent(), talentWeights));
    }

    private static Area lines(int weight, ScreeningRubric.Category category,
            List<ScreeningRubric.Criterion> criteria, ImportanceMarks marks) {
        Map<String, Integer> weights = new LinkedHashMap<>();
        criteria.stream().filter(criterion -> criterion.category() == category)
                .forEach(criterion -> weights.put(criterion.criterionId(), marks.of(criterion.text()).weight()));
        return new Area(weight, weights);
    }

    /** 조건형(있다/없다) 평가 항목의 ID. */
    public static Set<String> conditions(List<ScreeningRubric.Criterion> criteria) {
        return criteria.stream()
                .filter(criterion -> criterion.criterionType() == ScreeningRubric.CriterionType.CONDITION)
                .map(ScreeningRubric.Criterion::criterionId).collect(Collectors.toSet());
    }

    /**
     * 판정 하나의 몫. 충족은 2, 부분 충족은 그 절반인 1이고 나머지는 0이다. 조건형(있다/없다)에는 부분 충족이 없어 세지 않는다.
     * 0보다 크면 그 줄을 채운 것이다 (거르기). 필수 자격요건을 통과했는지는 passes로 본다.
     */
    public static int credit(CriterionMark mark, boolean condition) {
        if (mark == CriterionMark.MET) {
            return FULL;
        }
        return mark == CriterionMark.PARTIAL && !condition ? FULL / 2 : 0;
    }

    /**
     * 필수 자격요건을 통과하는 판정인가. 채운 것(충족, 부분 충족)에 확인 필요를 더한다. 서류로 알 수 없는 것 때문에 떨어뜨리지
     * 않고 면접에서 확인하며, 순서에서는 0으로 센다. 판정이 없는 것(null)은 통과가 아니다.
     */
    public static boolean passes(CriterionMark mark, boolean condition) {
        return mark == CriterionMark.UNKNOWN || credit(mark, condition) > 0;
    }

    /** 충족, 부분 충족한 평가 항목과 상으로 판정한 인재상을 센다. 클수록 앞에 선다. */
    public long value(Map<String, CriterionMark> marks, Collection<String> highTalents) {
        ToIntFunction<String> criterion = id -> credit(marks.get(id), conditions.contains(id));
        long qualification = qualifications.total();
        long preference = preferred.total();
        long talent = talents.total();
        return qualifications.earned(criterion) * preference * talent
                + preferred.earned(criterion) * qualification * talent
                + talents.earned(title -> highTalents.contains(title) ? FULL : 0) * qualification * preference;
    }

    /** 영역 하나. lines는 줄(평가 항목 ID나 인재상 제목)마다의 무게다. */
    private record Area(int weight, Map<String, Integer> lines) {

        /** 줄이 없는 영역은 얻은 값이 0이라 분모를 1로 둔다. */
        long total() {
            return lines.isEmpty() ? 1 : lines.values().stream().mapToLong(Integer::longValue).sum();
        }

        /** credit은 줄마다의 몫(0, 1, 2)이다. */
        long earned(ToIntFunction<String> credit) {
            return weight * lines.entrySet().stream()
                    .mapToLong(line -> (long) line.getValue() * credit.applyAsInt(line.getKey())).sum();
        }
    }
}
