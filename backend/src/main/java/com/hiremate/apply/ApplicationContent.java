package com.hiremate.apply;

import com.hiremate.global.ApiException;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.ApplicationFormSpec.CompanyQuestion;
import com.hiremate.posting.ApplicationFormSpec.SectionKind;
import com.hiremate.posting.DocumentType;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.function.UnaryOperator;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.springframework.http.HttpStatus;

/**
 * 공통 칸 지원서. 공고의 지원서 구성(ApplicationFormSpec)에 맞춰 지원자가 채운 경력, 프로젝트, 학력, 교육과 활동, 수상, 자격, 어학과
 * 회사 문항 답이다.
 * 제출하면 이 칸들이 지원서이고, 함께 올린 PDF는 원본으로만 남는다. 성과는 따로 두지 않고 그 경력 · 프로젝트의 줄에 둔다.
 * 올린 포트폴리오와 경험기술서는 칸에 나눠 넣지 않고 쪽 문서(documents)로 둔다. 쪽 문서가 생기기 전의 지원서는 그 내용이 프로젝트 칸에 있다.
 * 기간은 YYYY.MM이고 끝이 비면 재직 중 · 진행 중 · 재학 중이다.
 */
public record ApplicationContent(List<Career> careers, List<Project> projects, List<Education> education,
        List<Activity> activities, List<Award> awards, List<Certificate> certificates, List<Language> languages,
        List<Answer> answers, List<PageDocument> documents) {

    /** 칸이나 쪽 문서가 생기기 전에 저장한 지원서에는 activities, awards, languages, documents가 없다. 빈 목록으로 읽는다. */
    public ApplicationContent {
        activities = activities == null ? List.of() : activities;
        awards = awards == null ? List.of() : awards;
        languages = languages == null ? List.of() : languages;
        documents = documents == null ? List.of() : documents;
    }

    static final int MAX_CAREERS = 20;
    static final int MAX_PROJECTS = 30;
    static final int MAX_EDUCATION = 10;
    static final int MAX_ACTIVITIES = 20;
    static final int MAX_AWARDS = 20;
    static final int MAX_CERTIFICATES = 30;
    static final int MAX_LANGUAGES = 10;
    /** 한 일과 그림 설명을 합친 줄 수 */
    static final int MAX_LINES = 40;
    static final int MAX_LINE = 300;
    static final int MAX_SKILLS = 20;
    static final int MAX_SKILL = 50;
    static final int MAX_NAME = 100;
    static final int MAX_LABEL = 50;
    static final int MAX_TEAM = 20;
    static final int MAX_SOURCE_PAGES = 50;
    /** 쪽 문서의 쪽 하나에 담는 글 */
    static final int MAX_PAGE_TEXT = 10_000;

    private static final Pattern PERIOD = Pattern.compile("^(19|20)\\d{2}\\.(0[1-9]|1[0-2])$");

    public record Career(String company, String role, String start, String end, List<String> lines,
            CardSource source) {
    }

    /**
     * where는 프로젝트를 한 곳(회사, 학교, 개인 등), team은 적혀 있으면 인원이다.
     * 어느 서류에 그릴지는 drawnOn이 정한다.
     */
    public record Project(String name, String where, String start, String end, String team, List<String> lines,
            List<String> skills, CardSource source) {
    }

    public record Education(String school, String major, String degree, String start, String end,
            CardSource source) {
    }

    /** 교육 과정, 부트캠프, 동아리, 대외활동. where는 기관이나 단체다. 기간은 둘 다 비어도 된다. */
    public record Activity(String name, String where, String start, String end, List<String> lines,
            CardSource source) {
    }

    /** 수상. where는 상을 준 기관, date는 수상 시기(YYYY.MM)다. */
    public record Award(String name, String where, String date, List<String> lines, CardSource source) {
    }

    public record Certificate(String name, String date, CardSource source) {
    }

    /** 어학 시험. score는 점수나 등급(900, IH, N2)을 적힌 글 그대로 둔다. */
    public record Language(String name, String score, String date, CardSource source) {
    }

    /** question은 제출할 때의 문항 글 사본이다. 서버가 공고 구성에서 채운다. */
    public record Answer(String questionId, String question, String text) {
    }

    /**
     * 공고 구성에 맞는지 보고 앞뒤 공백과 빈 줄을 정리한 지원서. 답은 구성의 문항 순서로, 문항 글을 붙여 둔다.
     * 어기면 INVALID_INPUT이다: 꺼진 칸의 값, 비운 필수 칸, 구성에 없거나 빠진 문항, 길이 초과, 기간 형식, 끝이 시작보다 앞선 기간,
     * 함께 올리지 않은 파일이나 그 파일에 없는 쪽을 가리키는 출처와 쪽 문서. 쪽 수가 0이면 파일이 없다.
     * 포트폴리오나 경험기술서를 쪽 문서로 냈으면 필수인 프로젝트 칸을 비워도 된다.
     */
    ApplicationContent checked(ApplicationFormSpec form, int resumePages, int portfolioPages, int experiencePages) {
        List<Career> cleanCareers = list(careers).stream().map(ApplicationContent::clean).toList();
        List<Project> cleanProjects = list(projects).stream().map(ApplicationContent::clean).toList();
        List<Education> cleanEducation = list(education).stream().map(ApplicationContent::clean).toList();
        List<Activity> cleanActivities = activities.stream().map(ApplicationContent::clean).toList();
        List<Award> cleanAwards = awards.stream().map(ApplicationContent::clean).toList();
        List<Certificate> cleanCertificates = list(certificates).stream().map(ApplicationContent::clean).toList();
        List<Language> cleanLanguages = languages.stream().map(ApplicationContent::clean).toList();
        List<PageDocument> cleanDocuments = checkedDocuments(portfolioPages, experiencePages);
        require(cleanCareers.size() <= MAX_CAREERS && cleanProjects.size() <= MAX_PROJECTS
                && cleanEducation.size() <= MAX_EDUCATION && cleanActivities.size() <= MAX_ACTIVITIES
                && cleanAwards.size() <= MAX_AWARDS
                && cleanCertificates.size() <= MAX_CERTIFICATES && cleanLanguages.size() <= MAX_LANGUAGES);
        section(form, SectionKind.CAREER, cleanCareers.size());
        ApplicationFormSpec.FormSection projectSection = form.section(SectionKind.PROJECT);
        require((projectSection.enabled() || cleanProjects.isEmpty())
                && (!projectSection.required() || !cleanProjects.isEmpty() || !cleanDocuments.isEmpty()));
        section(form, SectionKind.EDUCATION, cleanEducation.size());
        section(form, SectionKind.ACTIVITY, cleanActivities.size());
        section(form, SectionKind.AWARD, cleanAwards.size());
        section(form, SectionKind.CERTIFICATE, cleanCertificates.size());
        section(form, SectionKind.LANGUAGE, cleanLanguages.size());
        boolean skills = projectSection.skills();
        cleanCareers.forEach(career -> require(filled(career.company(), MAX_NAME) && within(career.role(), MAX_LABEL)
                && lines(career.lines()) && period(career.start(), career.end(), true)));
        cleanProjects.forEach(project -> require(filled(project.name(), MAX_NAME)
                && within(project.where(), MAX_LABEL) && within(project.team(), MAX_TEAM) && lines(project.lines())
                && (skills || project.skills().isEmpty()) && project.skills().size() <= MAX_SKILLS
                && project.skills().stream().allMatch(skill -> skill.length() <= MAX_SKILL)
                && period(project.start(), project.end(), false)));
        cleanEducation.forEach(entry -> require(filled(entry.school(), MAX_NAME) && within(entry.major(), MAX_NAME)
                && within(entry.degree(), MAX_LABEL) && period(entry.start(), entry.end(), false)));
        cleanActivities.forEach(activity -> require(filled(activity.name(), MAX_NAME)
                && within(activity.where(), MAX_LABEL) && lines(activity.lines())
                && period(activity.start(), activity.end(), false)));
        cleanAwards.forEach(award -> require(filled(award.name(), MAX_NAME) && within(award.where(), MAX_LABEL)
                && lines(award.lines()) && (award.date() == null || PERIOD.matcher(award.date()).matches())));
        cleanCertificates.forEach(certificate -> require(filled(certificate.name(), MAX_NAME)
                && (certificate.date() == null || PERIOD.matcher(certificate.date()).matches())));
        cleanLanguages.forEach(language -> require(filled(language.name(), MAX_NAME)
                && within(language.score(), MAX_LABEL)
                && (language.date() == null || PERIOD.matcher(language.date()).matches())));
        Stream.of(cleanCareers.stream().map(Career::source), cleanProjects.stream().map(Project::source),
                cleanEducation.stream().map(Education::source), cleanActivities.stream().map(Activity::source),
                cleanAwards.stream().map(Award::source), cleanCertificates.stream().map(Certificate::source),
                cleanLanguages.stream().map(Language::source))
                .flatMap(Function.identity())
                .forEach(source -> require(source(source, resumePages, portfolioPages, experiencePages)));
        return new ApplicationContent(cleanCareers, cleanProjects, cleanEducation, cleanActivities, cleanAwards,
                cleanCertificates, cleanLanguages, checkedAnswers(form.questions()), cleanDocuments);
    }

    /** 쪽 문서로 낸 포트폴리오나 경험기술서. 없으면 그 서류는 프로젝트 칸으로 그린다. */
    Optional<PageDocument> document(DocumentType type) {
        return documents.stream().filter(document -> document.type() == type && !document.pages().isEmpty())
                .findFirst();
    }

    /** 쪽 문서로 낸 서류 종류. */
    public List<DocumentType> pagedTypes() {
        return documents.stream().filter(document -> !document.pages().isEmpty()).map(PageDocument::type).toList();
    }

    /**
     * 프로젝트 칸을 그릴 서류. 이력서, 경험기술서에서 읽은 프로젝트는 그 서류에, 나머지는 포트폴리오에 그린다.
     * 그 서류를 쪽 문서로 냈으면 문서를 그대로 두고 이력서에 그린다. ai 서버 cards.drawn_on과 같은 규칙이다.
     */
    DocumentType drawnOn(Project project) {
        CardSource.Kind from = project.source() == null ? null : project.source().kind();
        DocumentType type = from == CardSource.Kind.RESUME ? DocumentType.RESUME
                : from == CardSource.Kind.EXPERIENCE ? DocumentType.EXPERIENCE : DocumentType.PORTFOLIO;
        return document(type).isPresent() ? DocumentType.RESUME : type;
    }

    /** 빈 쪽을 빼고 쪽 순서로 둔 문서. 남는 쪽이 없는 문서는 뺀다. */
    private List<PageDocument> checkedDocuments(int portfolioPages, int experiencePages) {
        Set<DocumentType> types = EnumSet.noneOf(DocumentType.class);
        List<PageDocument> checked = new ArrayList<>();
        for (PageDocument document : documents) {
            require(document != null && document.type() != null && types.add(document.type())
                    && (document.type() == DocumentType.PORTFOLIO || document.type() == DocumentType.EXPERIENCE));
            int count = document.type() == DocumentType.PORTFOLIO ? portfolioPages : experiencePages;
            Set<Integer> numbers = new HashSet<>();
            for (PageDocument.Page page : document.pages()) {
                require(page != null && page.number() >= 1 && page.number() <= count && numbers.add(page.number())
                        && (page.text() == null || page.text().length() <= MAX_PAGE_TEXT));
            }
            List<PageDocument.Page> kept = document.pages().stream()
                    .filter(page -> page.text() != null && !page.text().isBlank())
                    .sorted(Comparator.comparingInt(PageDocument.Page::number))
                    .map(page -> new PageDocument.Page(page.number(), page.text().stripTrailing()))
                    .toList();
            if (!kept.isEmpty()) {
                checked.add(new PageDocument(document.type(), kept));
            }
        }
        return List.copyOf(checked);
    }

    /**
     * 자격과 어학 칸을 지원서의 자격증 글로 옮긴 것. 자격 다음에 어학을 한 줄에 하나씩, 취득 시기가 있으면 괄호에 적는다.
     * 어학은 이름 뒤에 점수를 적는다. 둘 다 없으면 null이다.
     */
    String certificateLines() {
        String lines = Stream.concat(
                certificates.stream().map(certificate -> dated(certificate.name(), certificate.date())),
                languages.stream().map(language -> dated(language.score() == null ? language.name()
                        : language.name() + " " + language.score(), language.date())))
                .collect(Collectors.joining("\n"));
        return lines.isEmpty() ? null : lines;
    }

    private static String dated(String name, String date) {
        return date == null ? name : name + " (" + date + ")";
    }

    private List<Answer> checkedAnswers(List<CompanyQuestion> questions) {
        Map<String, String> given = new HashMap<>();
        for (Answer answer : list(answers)) {
            require(answer != null && answer.questionId() != null && !given.containsKey(answer.questionId()));
            given.put(answer.questionId(), trim(answer.text()));
        }
        require(given.size() == questions.size());
        return questions.stream().map(question -> {
            String text = given.get(question.id());
            require(text != null && !text.isEmpty() && text.length() <= question.maxLength());
            return new Answer(question.id(), question.text(), text);
        }).toList();
    }

    private static void section(ApplicationFormSpec form, SectionKind kind, int count) {
        ApplicationFormSpec.FormSection section = form.section(kind);
        require((section.enabled() || count == 0) && (!section.required() || count > 0));
    }

    private static boolean period(String start, String end, boolean startRequired) {
        if (start == null) {
            return !startRequired && end == null;
        }
        return PERIOD.matcher(start).matches()
                && (end == null || PERIOD.matcher(end).matches() && end.compareTo(start) >= 0);
    }

    private static boolean source(CardSource source, int resumePages, int portfolioPages, int experiencePages) {
        if (source == null) {
            return true;
        }
        int pages = switch (source.kind()) {
            case RESUME -> resumePages;
            case PORTFOLIO -> portfolioPages;
            case EXPERIENCE -> experiencePages;
            case CHAT -> 0;
        };
        boolean file = source.kind() == CardSource.Kind.CHAT || pages > 0;
        return file && source.pages().size() <= MAX_SOURCE_PAGES
                && source.pages().stream().allMatch(page -> page >= 1 && page <= pages);
    }

    private static boolean lines(List<String> lines) {
        return lines.size() <= MAX_LINES && lines.stream().allMatch(line -> line.length() <= MAX_LINE);
    }

    private static boolean filled(String value, int max) {
        return value != null && within(value, max);
    }

    private static boolean within(String value, int max) {
        return value == null || value.length() <= max;
    }

    private static Career clean(Career career) {
        require(career != null);
        return new Career(trim(career.company()), trim(career.role()), trim(career.start()), trim(career.end()),
                kept(career.lines()), clean(career.source()));
    }

    private static Project clean(Project project) {
        require(project != null);
        return new Project(trim(project.name()), trim(project.where()), trim(project.start()), trim(project.end()),
                trim(project.team()), kept(project.lines()), List.copyOf(new LinkedHashSet<>(kept(project.skills()))),
                clean(project.source()));
    }

    private static Education clean(Education entry) {
        require(entry != null);
        return new Education(trim(entry.school()), trim(entry.major()), trim(entry.degree()), trim(entry.start()),
                trim(entry.end()), clean(entry.source()));
    }

    private static Activity clean(Activity activity) {
        require(activity != null);
        return new Activity(trim(activity.name()), trim(activity.where()), trim(activity.start()),
                trim(activity.end()), kept(activity.lines()), clean(activity.source()));
    }

    private static Award clean(Award award) {
        require(award != null);
        return new Award(trim(award.name()), trim(award.where()), trim(award.date()), kept(award.lines()),
                clean(award.source()));
    }

    private static Certificate clean(Certificate certificate) {
        require(certificate != null);
        return new Certificate(trim(certificate.name()), trim(certificate.date()), clean(certificate.source()));
    }

    private static Language clean(Language language) {
        require(language != null);
        return new Language(trim(language.name()), trim(language.score()), trim(language.date()),
                clean(language.source()));
    }

    /** 쪽을 오름차순으로 한 번씩 둔 출처. 종류가 없으면 INVALID_INPUT이다. */
    private static CardSource clean(CardSource source) {
        if (source == null) {
            return null;
        }
        require(source.kind() != null && list(source.pages()).stream().allMatch(Objects::nonNull));
        return new CardSource(source.kind(), list(source.pages()).stream().distinct().sorted().toList());
    }

    /** 앞뒤 공백을 지운 글. 비면 null이다. */
    private static String trim(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }

    private static List<String> kept(List<String> values) {
        return list(values).stream().map(ApplicationContent::trim).filter(Objects::nonNull).toList();
    }

    /**
     * 모든 글 칸(회사, 역할, 이름, 소속, 인원, 줄, 기술, 학교, 전공, 학위, 활동 이름과 기관, 상 이름과 기관,
     * 자격 이름, 어학 시험 이름과 점수, 문항, 답, 쪽 문서)에 mask를 적용한 사본.
     * 기간과 출처는 그대로 둔다. 서류 본문과 같은 규칙으로 가려 HR 화면과 AI에 줄 때 쓴다.
     */
    ApplicationContent masked(UnaryOperator<String> mask) {
        UnaryOperator<String> text = value -> value == null ? null : mask.apply(value);
        return new ApplicationContent(
                list(careers).stream().map(career -> new Career(text.apply(career.company()),
                        text.apply(career.role()), career.start(), career.end(), all(career.lines(), text),
                        career.source())).toList(),
                list(projects).stream().map(project -> new Project(text.apply(project.name()),
                        text.apply(project.where()), project.start(), project.end(), text.apply(project.team()),
                        all(project.lines(), text), all(project.skills(), text), project.source())).toList(),
                list(education).stream().map(entry -> new Education(text.apply(entry.school()),
                        text.apply(entry.major()), text.apply(entry.degree()), entry.start(), entry.end(),
                        entry.source())).toList(),
                activities.stream().map(activity -> new Activity(text.apply(activity.name()),
                        text.apply(activity.where()), activity.start(), activity.end(), all(activity.lines(), text),
                        activity.source())).toList(),
                awards.stream().map(award -> new Award(text.apply(award.name()), text.apply(award.where()),
                        award.date(), all(award.lines(), text), award.source())).toList(),
                list(certificates).stream().map(certificate -> new Certificate(text.apply(certificate.name()),
                        certificate.date(), certificate.source())).toList(),
                languages.stream().map(language -> new Language(text.apply(language.name()),
                        text.apply(language.score()), language.date(), language.source())).toList(),
                list(answers).stream().map(answer -> new Answer(answer.questionId(), text.apply(answer.question()),
                        text.apply(answer.text()))).toList(),
                documents.stream().map(document -> new PageDocument(document.type(), document.pages().stream()
                        .map(page -> new PageDocument.Page(page.number(), text.apply(page.text()))).toList()))
                        .toList());
    }

    private static List<String> all(List<String> values, UnaryOperator<String> mask) {
        return list(values).stream().map(mask).toList();
    }

    private static <T> List<T> list(List<T> values) {
        return values == null ? List.of() : values;
    }

    private static void require(boolean ok) {
        if (!ok) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Fill in the required items.");
        }
    }
}
