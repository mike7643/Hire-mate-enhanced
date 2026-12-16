package com.hiremate.company;

import java.util.Collection;
import java.util.List;

/**
 * 중요도를 정한 줄의 글. 공고의 필수 표시(RequiredCriteria)처럼 글로 가리킨다. 여기에 없는 줄은 보통이다.
 *
 * @param high 높음으로 정한 줄
 * @param low 낮음으로 정한 줄. 높음에도 있으면 높음으로 본다
 */
public record ImportanceMarks(List<String> high, List<String> low) {

    public static final ImportanceMarks NONE = new ImportanceMarks(List.of(), List.of());

    public ImportanceMarks {
        List<String> highs = high == null ? List.of() : high.stream().distinct().toList();
        high = highs;
        low = low == null ? List.of() : low.stream().distinct().filter(text -> !highs.contains(text)).toList();
    }

    public Importance of(String text) {
        if (high.contains(text)) {
            return Importance.HIGH;
        }
        return low.contains(text) ? Importance.LOW : Importance.NORMAL;
    }

    /** texts에 있는 줄의 표시만 남긴다. */
    public ImportanceMarks within(Collection<String> texts) {
        return new ImportanceMarks(high.stream().filter(texts::contains).toList(),
                low.stream().filter(texts::contains).toList());
    }
}
