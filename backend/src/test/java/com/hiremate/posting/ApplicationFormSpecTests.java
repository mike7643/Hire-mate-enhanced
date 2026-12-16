package com.hiremate.posting;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import com.hiremate.global.ApiException;
import com.hiremate.posting.ApplicationFormSpec.CompanyQuestion;
import com.hiremate.posting.ApplicationFormSpec.FilePolicy;
import com.hiremate.posting.ApplicationFormSpec.FormSection;
import com.hiremate.posting.ApplicationFormSpec.SectionKind;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.IntStream;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ApplicationFormSpecTests {

    @Test
    @DisplayName("기본 구성은 블라인드 여부와 상관없이 검사를 통과한다")
    void defaultsPassValidation() {
        ApplicationFormSpec defaults = ApplicationFormSpec.defaults().normalized();

        assertThatCode(() -> defaults.validate(false)).doesNotThrowAnyException();
        assertThatCode(() -> defaults.validate(true)).doesNotThrowAnyException();
        assertThat(defaults.sections()).extracting(FormSection::kind).containsExactly(SectionKind.CAREER,
                SectionKind.PROJECT, SectionKind.EDUCATION, SectionKind.ACTIVITY, SectionKind.AWARD,
                SectionKind.CERTIFICATE, SectionKind.LANGUAGE);
        assertThat(defaults.section(SectionKind.ACTIVITY).enabled()).isTrue();
        assertThat(defaults.section(SectionKind.ACTIVITY).required()).isFalse();
        assertThat(defaults.section(SectionKind.AWARD).enabled()).isTrue();
        assertThat(defaults.section(SectionKind.LANGUAGE).enabled()).isTrue();
        assertThat(defaults.section(SectionKind.LANGUAGE).required()).isFalse();
        assertThat(defaults.files()).isEqualTo(FilePolicy.OPTIONAL);
        assertThat(defaults.questions()).extracting(CompanyQuestion::text, CompanyQuestion::maxLength)
                .containsExactly(tuple("지원 동기와 입사 후 하고 싶은 일", 500),
                        tuple("가장 어려웠던 문제와 해결 과정", 800));
    }

    @Test
    @DisplayName("칸 종류가 겹치거나 빠지거나, 꺼진 칸이 필수거나, 프로젝트 아닌 칸에 기술을 켜면 막는다")
    void rejectsBrokenSections() {
        List<FormSection> sections = ApplicationFormSpec.defaults().sections();

        assertInvalid(withSections(List.of(sections.get(0), sections.get(0), sections.get(2), sections.get(3))));
        assertInvalid(withSections(sections.subList(0, 3)));
        assertInvalid(withSection(new FormSection(SectionKind.CAREER, false, true, false)));
        assertInvalid(withSection(new FormSection(SectionKind.CAREER, true, false, true)));
    }

    @Test
    @DisplayName("문항이 11개거나, 글이 비거나 300자를 넘거나, 길이가 정한 값이 아니거나, ID가 겹치면 막는다")
    void rejectsBrokenQuestions() {
        List<CompanyQuestion> eleven = IntStream.range(0, 11)
                .mapToObj(i -> new CompanyQuestion("q" + i, "문항 " + i, 500)).toList();

        assertInvalid(withQuestions(eleven));
        assertInvalid(withQuestions(List.of(new CompanyQuestion("q1", " ", 500))));
        assertInvalid(withQuestions(List.of(new CompanyQuestion("q1", "가".repeat(301), 500))));
        assertInvalid(withQuestions(List.of(new CompanyQuestion("q1", "지원 동기", 300))));
        assertInvalid(withQuestions(List.of(new CompanyQuestion("q1", "지원 동기", 500),
                new CompanyQuestion("q1", "해결 과정", 800))));
    }

    @Test
    @DisplayName("블라인드 채용은 학력 칸을 켤 수 없다")
    void blindPostingCannotTurnOnEducation() {
        ApplicationFormSpec form = withSection(new FormSection(SectionKind.EDUCATION, true, false, false));

        assertThatCode(() -> form.validate(false)).doesNotThrowAnyException();
        assertThatThrownBy(() -> form.validate(true)).isInstanceOfSatisfying(ApiException.class,
                exception -> assertThat(exception.code()).isEqualTo("INVALID_FORM"));
    }

    @Test
    @DisplayName("차별 문항은 주제 이름을 메시지로 막는다")
    void rejectsBlockedQuestion() {
        ApplicationFormSpec form = withQuestions(List.of(new CompanyQuestion("q1", "결혼 여부를 적어 주세요", 100)));

        assertThatThrownBy(() -> form.validate(false)).isInstanceOfSatisfying(ApiException.class, exception -> {
            assertThat(exception.code()).isEqualTo("BLOCKED_QUESTION");
            assertThat(exception.getMessage()).isEqualTo("혼인 여부");
        });
    }

    @Test
    @DisplayName("ID가 빈 문항에 서로 다른 ID를 채우고, 있는 ID와 글 앞뒤 공백은 정리한다")
    void normalizedFillsIds() {
        ApplicationFormSpec form = withQuestions(List.of(new CompanyQuestion(null, " 지원 동기 ", 500),
                new CompanyQuestion("", "해결 과정", 800), new CompanyQuestion("keep", "협업", 100))).normalized();

        assertThat(form.questions()).extracting(CompanyQuestion::text).containsExactly("지원 동기", "해결 과정", "협업");
        assertThat(form.questions().get(0).id()).isNotBlank().isNotEqualTo(form.questions().get(1).id());
        assertThat(form.questions().get(1).id()).isNotBlank();
        assertThat(form.questions().get(2).id()).isEqualTo("keep");
    }

    private static void assertInvalid(ApplicationFormSpec form) {
        assertThatThrownBy(() -> form.validate(false)).isInstanceOfSatisfying(ApiException.class,
                exception -> assertThat(exception.code()).isEqualTo("INVALID_FORM"));
    }

    private static ApplicationFormSpec withSections(List<FormSection> sections) {
        ApplicationFormSpec defaults = ApplicationFormSpec.defaults();
        return new ApplicationFormSpec(sections, defaults.files(), defaults.normalized().questions());
    }

    private static ApplicationFormSpec withSection(FormSection replaced) {
        List<FormSection> sections = new ArrayList<>(ApplicationFormSpec.defaults().sections());
        sections.replaceAll(section -> section.kind() == replaced.kind() ? replaced : section);
        return withSections(sections);
    }

    private static ApplicationFormSpec withQuestions(List<CompanyQuestion> questions) {
        ApplicationFormSpec defaults = ApplicationFormSpec.defaults();
        return new ApplicationFormSpec(defaults.sections(), defaults.files(), questions);
    }
}
