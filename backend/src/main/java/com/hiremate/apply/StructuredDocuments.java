package com.hiremate.apply;

import com.hiremate.apply.ApplicationContent.Activity;
import com.hiremate.apply.ApplicationContent.Answer;
import com.hiremate.apply.ApplicationContent.Award;
import com.hiremate.apply.ApplicationContent.Career;
import com.hiremate.apply.ApplicationContent.Education;
import com.hiremate.apply.ApplicationContent.Project;
import com.hiremate.apply.NormalizedDocument.Block;
import com.hiremate.apply.NormalizedDocument.ListItem;
import com.hiremate.apply.NormalizedDocument.Listing;
import com.hiremate.apply.NormalizedDocument.Metadata;
import com.hiremate.apply.NormalizedDocument.Paragraph;
import com.hiremate.apply.NormalizedDocument.Section;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.ApplicationFormSpec.SectionKind;
import com.hiremate.posting.DocumentType;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * 공통 칸 지원서를 서류 행에 넣을 정제 문서로 그린다. 경력, 학력 같은 칸은 이력서, 문항 답은 자기소개서다.
 * 포트폴리오와 경험기술서는 지원자가 확인한 쪽 문서를 실제 쪽 번호로 그대로 옮긴다. 쪽 문서가 없으면 프로젝트 칸으로 그린다.
 * 그래서 분석 Agent, AI Chat, 검색, 서류 보기 화면이 PDF 정제 문서와 같은 길로 지원서를 읽는다. 칸으로 그린 서류는 모두 1쪽이다.
 * 빈 칸은 그리지 않는다.
 */
final class StructuredDocuments {

    private static final List<Integer> PAGE = List.of(1);

    private StructuredDocuments() {
    }

    /**
     * 경력, 이력서에 그릴 프로젝트(drawnOn), 학력, 교육과 활동, 수상을 구성 순서대로. 교육, 활동과 수상은 출처와 관계없이 그린다.
     * 모두 비면 empty다.
     */
    static Optional<NormalizedDocument> resume(UUID documentId, ApplicationContent content, ApplicationFormSpec form) {
        Ids ids = new Ids();
        List<Block> blocks = new ArrayList<>();
        List<Project> projects = content.projects().stream()
                .filter(project -> content.drawnOn(project) == DocumentType.RESUME).toList();
        for (ApplicationFormSpec.FormSection section : form.sections()) {
            if (section.kind() == SectionKind.CAREER && !content.careers().isEmpty()) {
                blocks.add(new Section(ids.block(), PAGE, SectionKind.CAREER.label(),
                        content.careers().stream().map(career -> career(career, ids)).toList()));
            } else if (section.kind() == SectionKind.PROJECT && !projects.isEmpty()) {
                blocks.add(new Section(ids.block(), PAGE, SectionKind.PROJECT.label(),
                        projects.stream().map(project -> project(project, ids)).toList()));
            } else if (section.kind() == SectionKind.EDUCATION && !content.education().isEmpty()) {
                blocks.add(new Section(ids.block(), PAGE, SectionKind.EDUCATION.label(),
                        content.education().stream().map(entry -> education(entry, ids)).toList()));
            } else if (section.kind() == SectionKind.ACTIVITY && !content.activities().isEmpty()) {
                blocks.add(new Section(ids.block(), PAGE, SectionKind.ACTIVITY.label(),
                        content.activities().stream().map(activity -> activity(activity, ids)).toList()));
            } else if (section.kind() == SectionKind.AWARD && !content.awards().isEmpty()) {
                blocks.add(new Section(ids.block(), PAGE, SectionKind.AWARD.label(),
                        content.awards().stream().map(award -> award(award, ids)).toList()));
            }
        }
        return document(documentId, "resume", "이력서", blocks);
    }

    /** 포트폴리오의 쪽 문서. 없으면 포트폴리오에 그릴 프로젝트 칸이고, 그것도 없으면 empty다. */
    static Optional<NormalizedDocument> portfolio(UUID documentId, ApplicationContent content) {
        return pagesOrProjects(documentId, "portfolio", DocumentType.PORTFOLIO, content);
    }

    /** 경험기술서의 쪽 문서. 없으면 경험기술서에서 읽은 프로젝트 칸이고, 그것도 없으면 empty다. */
    static Optional<NormalizedDocument> experience(UUID documentId, ApplicationContent content) {
        return pagesOrProjects(documentId, "experience", DocumentType.EXPERIENCE, content);
    }

    private static Optional<NormalizedDocument> pagesOrProjects(UUID documentId, String type, DocumentType kind,
            ApplicationContent content) {
        Ids ids = new Ids();
        Optional<PageDocument> pages = content.document(kind);
        if (pages.isPresent()) {
            List<Block> blocks = pages.get().pages().stream()
                    .flatMap(page -> PageMarkdown.blocks(kind.label(), page, ids::block, ids::item).stream())
                    .toList();
            int count = pages.get().pages().getLast().number();
            return blocks.isEmpty() ? Optional.empty() : Optional.of(new NormalizedDocument("1.0",
                    new Metadata(documentId, type, kind.label(), count), blocks));
        }
        List<Project> drawn = content.projects().stream()
                .filter(project -> content.drawnOn(project) == kind).toList();
        if (drawn.isEmpty()) {
            return Optional.empty();
        }
        Block projects = new Section(ids.block(), PAGE, SectionKind.PROJECT.label(),
                drawn.stream().map(project -> project(project, ids)).toList());
        return document(documentId, type, kind.label(), List.of(projects));
    }

    /** 문항마다 섹션(제목은 문항, 문단은 답). 문항이 없으면 empty다. */
    static Optional<NormalizedDocument> coverLetter(UUID documentId, ApplicationContent content) {
        Ids ids = new Ids();
        List<Block> blocks = content.answers().stream()
                .map(answer -> (Block) answerSection(answer, ids))
                .toList();
        return document(documentId, "cover_letter", "자기소개서", blocks);
    }

    private static Optional<NormalizedDocument> document(UUID documentId, String type, String title,
            List<Block> blocks) {
        if (blocks.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(new NormalizedDocument("1.0", new Metadata(documentId, type, title, 1), blocks));
    }

    private static Block career(Career career, Ids ids) {
        String title = joined(career.company(), career.role(), period(career.start(), career.end(), "재직 중"));
        return new Section(ids.block(), PAGE, title, lines(career.lines(), ids));
    }

    private static Block project(Project project, Ids ids) {
        List<Block> blocks = new ArrayList<>();
        if (present(project.where())) {
            blocks.add(new Paragraph(ids.block(), PAGE, "소속: " + project.where()));
        }
        if (present(project.team())) {
            blocks.add(new Paragraph(ids.block(), PAGE, "인원: " + project.team()));
        }
        blocks.addAll(lines(project.lines(), ids));
        if (!project.skills().isEmpty()) {
            blocks.add(new Paragraph(ids.block(), PAGE, "기술 · 도구: " + String.join(", ", project.skills())));
        }
        return new Section(ids.block(), PAGE, joined(project.name(), period(project.start(), project.end(), "진행 중")),
                blocks);
    }

    private static Block education(Education entry, Ids ids) {
        return new Paragraph(ids.block(), PAGE, joined(entry.school(), entry.major(), entry.degree(),
                period(entry.start(), entry.end(), "재학 중")));
    }

    /** 시기가 하나(시작과 끝이 같음)인 카드는 그 달만 적는다. */
    private static Block activity(Activity activity, Ids ids) {
        String when = present(activity.start()) && activity.start().equals(activity.end()) ? activity.start()
                : period(activity.start(), activity.end(), "진행 중");
        return new Section(ids.block(), PAGE, joined(activity.name(), activity.where(), when),
                lines(activity.lines(), ids));
    }

    private static Block award(Award award, Ids ids) {
        return new Section(ids.block(), PAGE, joined(award.name(), award.where(), award.date()),
                lines(award.lines(), ids));
    }

    private static Section answerSection(Answer answer, Ids ids) {
        return new Section(ids.block(), PAGE, answer.question(),
                List.of(new Paragraph(ids.block(), PAGE, answer.text())));
    }

    private static List<Block> lines(List<String> lines, Ids ids) {
        if (lines.isEmpty()) {
            return List.of();
        }
        return List.of(new Listing(ids.block(), PAGE,
                lines.stream().map(line -> new ListItem(ids.item(), line, PAGE, List.of())).toList()));
    }

    private static String period(String start, String end, String ongoing) {
        if (!present(start)) {
            return null;
        }
        return start + " ~ " + (present(end) ? end : ongoing);
    }

    private static String joined(String... parts) {
        return Stream.of(parts).filter(StructuredDocuments::present).collect(Collectors.joining(" · "));
    }

    private static boolean present(String value) {
        return value != null && !value.isBlank();
    }

    /** 문서 안에서 겹치지 않는 블록 ID(b1, b2 …)와 목록 항목 ID(i1, i2 …). */
    private static final class Ids {
        private int blocks;
        private int items;

        String block() {
            return "b" + ++blocks;
        }

        String item() {
            return "i" + ++items;
        }
    }
}
