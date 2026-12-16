package com.hiremate.posting;

import com.hiremate.global.ApiException;
import java.util.EnumSet;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.HttpStatus;

/**
 * 공고마다 HR이 정하는 지원서 구성. 공통 칸(경력, 프로젝트, 학력, 교육과 활동, 수상, 자격, 어학)을 켜고 끄고 필수와 순서를 정하고,
 * 이력서 · 포트폴리오 파일을 받을지와 회사 문항을 정한다. 칸 목록 순서가 지원 화면 순서다.
 * 공통 칸은 모든 기업이 같아 분석과 비교가 한 모양을 유지한다. 그 밖에 물을 것은 회사 문항으로 넣는다.
 *
 * @param sections 모든 종류의 칸이 한 번씩 들어 있다
 * @param questions 회사 문항. 지원자는 모두 답한다
 */
public record ApplicationFormSpec(List<FormSection> sections, FilePolicy files, List<CompanyQuestion> questions) {

    /** 회사 문항 답 길이. 100자는 화면에서 "짧은 답"이다. */
    public static final Set<Integer> LENGTHS = Set.of(100, 500, 800, 1000);

    static final int MAX_QUESTIONS = 10;
    static final int MAX_QUESTION_TEXT = 300;

    /**
     * 지원서의 공통 칸.
     *
     * @param required 지원자가 하나 이상 채워야 한다. 켠 칸만 필수일 수 있다
     * @param skills 프로젝트 카드에 기술 · 도구 칸을 둔다. 프로젝트 칸만 켤 수 있다
     */
    public record FormSection(SectionKind kind, boolean enabled, boolean required, boolean skills) {
    }

    public enum SectionKind {
        CAREER("경력"),
        PROJECT("프로젝트"),
        EDUCATION("학력"),
        ACTIVITY("교육, 활동"),
        AWARD("수상"),
        CERTIFICATE("자격"),
        LANGUAGE("어학");

        private final String label;

        SectionKind(String label) {
            this.label = label;
        }

        public String label() {
            return label;
        }
    }

    /** 이력서 · 포트폴리오 PDF. 필수면 둘 중 하나 이상을 올려야 한다. 파일을 받으면 경험기술서 PDF도 선택으로 받는다. */
    public enum FilePolicy {
        NONE,
        OPTIONAL,
        REQUIRED
    }

    /**
     * 회사 문항. 자기소개서 대신 기업이 정한 문항에 답한다.
     *
     * @param id 지원서의 답이 가리키는 값. 비어 오면 저장할 때 채운다
     * @param maxLength 답 길이 (LENGTHS 중 하나)
     */
    public record CompanyQuestion(String id, String text, int maxLength) {
    }

    /** HireMate 기본 구성. 공고를 처음 저장할 때 쓴다. 학력은 블라인드 채용에서 켤 수 없어 꺼 둔다. */
    public static ApplicationFormSpec defaults() {
        return new ApplicationFormSpec(List.of(
                new FormSection(SectionKind.CAREER, true, false, false),
                new FormSection(SectionKind.PROJECT, true, false, true),
                new FormSection(SectionKind.EDUCATION, false, false, false),
                new FormSection(SectionKind.ACTIVITY, true, false, false),
                new FormSection(SectionKind.AWARD, true, false, false),
                new FormSection(SectionKind.CERTIFICATE, true, false, false),
                new FormSection(SectionKind.LANGUAGE, true, false, false)),
                FilePolicy.OPTIONAL,
                List.of(new CompanyQuestion("q1", "지원 동기와 입사 후 하고 싶은 일", 500),
                        new CompanyQuestion("q2", "가장 어려웠던 문제와 해결 과정", 800)));
    }

    /** 문항 글 앞뒤 공백을 지우고 비어 있는 문항 ID를 채운 사본. */
    public ApplicationFormSpec normalized() {
        if (questions == null) {
            return this;
        }
        return new ApplicationFormSpec(sections, files, questions.stream()
                .map(question -> question == null ? null : new CompanyQuestion(
                        question.id() == null || question.id().isBlank() ? UUID.randomUUID().toString()
                                : question.id().trim(),
                        question.text() == null ? null : question.text().trim(), question.maxLength()))
                .toList());
    }

    /** 구성을 어기면 INVALID_FORM, 차별 문항이면 메시지가 주제 이름인 BLOCKED_QUESTION이다. */
    public void validate(boolean blind) {
        if (sections == null || files == null || questions == null || sections.size() != SectionKind.values().length) {
            throw invalid();
        }
        Set<SectionKind> kinds = EnumSet.noneOf(SectionKind.class);
        for (FormSection section : sections) {
            if (section == null || section.kind() == null || !kinds.add(section.kind())
                    || section.required() && !section.enabled()
                    || section.skills() && section.kind() != SectionKind.PROJECT
                    || blind && section.kind() == SectionKind.EDUCATION && section.enabled()) {
                throw invalid();
            }
        }
        if (questions.size() > MAX_QUESTIONS) {
            throw invalid();
        }
        Set<String> ids = new HashSet<>();
        for (CompanyQuestion question : questions) {
            if (question == null || question.id() == null || question.id().isBlank() || !ids.add(question.id())
                    || question.text() == null || question.text().isBlank()
                    || question.text().length() > MAX_QUESTION_TEXT || !LENGTHS.contains(question.maxLength())) {
                throw invalid();
            }
        }
        for (CompanyQuestion question : questions) {
            QuestionGuard.blockedTopic(question.text()).ifPresent(topic -> {
                throw new ApiException(HttpStatus.BAD_REQUEST, "BLOCKED_QUESTION", topic);
            });
        }
    }

    /** 이 종류의 칸. 검사를 마친 구성에는 늘 있다. */
    public FormSection section(SectionKind kind) {
        return sections.stream().filter(section -> section.kind() == kind).findFirst().orElseThrow();
    }

    private static ApiException invalid() {
        return new ApiException(HttpStatus.BAD_REQUEST, "INVALID_FORM", "Invalid application form.");
    }
}
