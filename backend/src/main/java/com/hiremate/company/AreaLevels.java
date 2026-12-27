package com.hiremate.company;

import jakarta.validation.constraints.NotNull;

/**
 * 서류 전형 순서에 쓰는 영역 비중. 영역마다 높음, 보통, 낮음 중 하나이고 무게는 줄 중요도(Importance)와 같다.
 * 합격, 불합격을 정하지 않고 지원자에게 점수로 보여 주지 않는다.
 *
 * @param qualification 자격요건
 * @param preference 우대사항
 * @param talent 인재상
 */
public record AreaLevels(@NotNull Importance qualification, @NotNull Importance preference,
        @NotNull Importance talent) {

    public static final AreaLevels DEFAULT = new AreaLevels(Importance.HIGH, Importance.LOW, Importance.NORMAL);

    public AreaWeights weights() {
        return new AreaWeights(qualification.weight(), preference.weight(), talent.weight());
    }
}
