package com.hiremate.company;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ImportanceMarksTests {

    @Test
    @DisplayName("표시하지 않은 글은 보통이고, 높음과 낮음에 함께 있으면 높음만 남긴다")
    void readsImportance() {
        ImportanceMarks marks = new ImportanceMarks(List.of("협업", "협업"), List.of("협업", "끈기"));

        assertThat(marks).isEqualTo(new ImportanceMarks(List.of("협업"), List.of("끈기")));
        assertThat(marks.of("협업")).isEqualTo(Importance.HIGH);
        assertThat(marks.of("끈기")).isEqualTo(Importance.LOW);
        assertThat(marks.of("도전")).isEqualTo(Importance.NORMAL);
        assertThat(new ImportanceMarks(null, null)).isEqualTo(ImportanceMarks.NONE);
    }

    @Test
    @DisplayName("지금 있는 글의 표시만 남긴다")
    void keepsOnlyKnownTexts() {
        assertThat(new ImportanceMarks(List.of("협업", "예전"), List.of("끈기")).within(List.of("협업")))
                .isEqualTo(new ImportanceMarks(List.of("협업"), List.of()));
    }
}
