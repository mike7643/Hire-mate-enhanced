package com.hiremate.apply;

import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.apply.ApplicationContent.Certificate;
import com.hiremate.apply.ApplicationContent.Language;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class ApplicationContentTests {

    @Test
    void savedContentWithoutNewSectionsReadsEmpty() throws Exception {
        ApplicationContent content = JsonMapper.builder().build().readValue(
                "{\"careers\":[],\"projects\":[],\"education\":[],\"certificates\":[],\"answers\":[]}",
                ApplicationContent.class);

        assertThat(content.activities()).isEmpty();
        assertThat(content.languages()).isEmpty();
    }

    @Test
    @DisplayName("자격증 글에 자격 다음으로 어학의 이름, 점수, 취득 시기를 적고, 빈 값은 뺀다")
    void certificateLinesListLanguagesAfterCertificates() {
        assertThat(content(List.of(new Certificate("정보처리기사", "2020.11", null)),
                List.of(new Language("TOEIC", "900", "2025.03", null), new Language("OPIc", "IH", null, null),
                        new Language("JLPT", null, null, null))).certificateLines())
                .isEqualTo("정보처리기사 (2020.11)\nTOEIC 900 (2025.03)\nOPIc IH\nJLPT");
        assertThat(content(List.of(), List.of(new Language("TOEIC", "900", null, null))).certificateLines())
                .isEqualTo("TOEIC 900");
        assertThat(content(List.of(), List.of()).certificateLines()).isNull();
    }

    @Test
    @DisplayName("가린 사본은 어학의 이름과 점수에도 같은 규칙을 쓴다")
    void maskCoversLanguages() {
        ApplicationContent masked = content(List.of(), List.of(new Language("한빛대 어학시험", "한빛 1급", "2025.03", null)))
                .masked(text -> text.replace("한빛", "OO"));

        assertThat(masked.languages()).containsExactly(new Language("OO대 어학시험", "OO 1급", "2025.03", null));
    }

    private static ApplicationContent content(List<Certificate> certificates, List<Language> languages) {
        return new ApplicationContent(List.of(), List.of(), List.of(), List.of(), List.of(), certificates,
                languages, List.of(), List.of());
    }
}
