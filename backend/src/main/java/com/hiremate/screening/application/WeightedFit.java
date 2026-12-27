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

/**
 * 서류 전형 지원자를 세우는 값. 영역마다 충족한 줄의 중요도 합을 영역 전체의 중요도 합으로 나눈 뒤 영역 비중을 곱해 더한다.
 * 저장된 판정만 읽으므로 모델을 부르지 않고 같은 자료면 같은 값이다.
 *
 * <p>나눗셈을 하지 않고 세 영역의 중요도 합을 곱한 공통 분모로 맞춘 정수로 계산한다. 소수 오차로 같은 지원자의 순서가 갈리지 않는다.
 * 값의 크기에는 뜻이 없어 점수로 보여 주지 않는다.
 */
public final class WeightedFit {

    private final Area qualifications;
    private final Area preferred;
    private final Area talents;

    private WeightedFit(Area qualifications, Area preferred, Area talents) {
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
        return new WeightedFit(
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

    /** 충족(MET)한 평가 항목과 상으로 판정한 인재상만 센다. 클수록 앞에 선다. */
    public long value(Map<String, CriterionMark> marks, Collection<String> highTalents) {
        List<String> met = marks.entrySet().stream().filter(entry -> entry.getValue() == CriterionMark.MET)
                .map(Map.Entry::getKey).toList();
        long qualification = qualifications.total();
        long preference = preferred.total();
        long talent = talents.total();
        return qualifications.earned(met) * preference * talent + preferred.earned(met) * qualification * talent
                + talents.earned(highTalents) * qualification * preference;
    }

    /** 영역 하나. lines는 줄(평가 항목 ID나 인재상 제목)마다의 무게다. */
    private record Area(int weight, Map<String, Integer> lines) {

        /** 줄이 없는 영역은 얻은 값이 0이라 분모를 1로 둔다. */
        long total() {
            return lines.isEmpty() ? 1 : lines.values().stream().mapToLong(Integer::longValue).sum();
        }

        long earned(Collection<String> keys) {
            return weight * lines.entrySet().stream().filter(line -> keys.contains(line.getKey()))
                    .mapToLong(Map.Entry::getValue).sum();
        }
    }
}
