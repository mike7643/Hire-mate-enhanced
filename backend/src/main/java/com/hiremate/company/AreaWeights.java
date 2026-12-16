package com.hiremate.company;

import com.hiremate.global.ApiException;
import java.util.stream.IntStream;
import org.springframework.http.HttpStatus;

/**
 * 서류 전형 순서에 쓰는 영역 비중(%). 합격, 불합격을 정하지 않고 지원자에게 점수로 보여 주지 않는다.
 *
 * @param qualification 자격요건
 * @param preference 우대사항
 * @param talent 인재상
 */
public record AreaWeights(int qualification, int preference, int talent) {

    public static final AreaWeights DEFAULT = new AreaWeights(50, 20, 30);

    private static final int TOTAL = 100;
    private static final int STEP = 5;

    /** 각각 0~100의 5 단위이고 합계가 100이어야 한다. 어기면 400 INVALID_WEIGHTS다. */
    public AreaWeights checked() {
        boolean inRange = IntStream.of(qualification, preference, talent)
                .allMatch(weight -> weight >= 0 && weight <= TOTAL && weight % STEP == 0);
        if (!inRange || qualification + preference + talent != TOTAL) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_WEIGHTS",
                    "Area weights must be multiples of 5 that add up to 100.");
        }
        return this;
    }
}
