package com.hiremate.apply;

import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.apply.ApplicationContent.Activity;
import com.hiremate.apply.ApplicationContent.Award;
import com.hiremate.apply.ApplicationContent.Career;
import com.hiremate.apply.ApplicationContent.Project;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.DocumentType;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class StructuredDocumentsTests {

    @Test
    @DisplayName("경력은 회사 · 직무 · 기간을 제목으로, 한 일을 목록으로 그린다. 끝이 비면 재직 중이다")
    void rendersCareerAsSection() {
        ApplicationContent content = new ApplicationContent(List.of(
                new Career("한빛정보시스템", "백엔드 개발", "2021.03", "2023.02",
                        List.of("주문 · 결제 서버 개발과 운영", "결제 API 응답 시간을 820ms에서 490ms로 줄임"), null),
                new Career("다온커머스", "서버 개발", "2023.03", null, List.of(), null)),
                List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of());
        UUID id = UUID.randomUUID();

        var resume = StructuredDocuments.resume(id, content, ApplicationFormSpec.defaults()).orElseThrow();

        assertThat(resume.document().id()).isEqualTo(id);
        assertThat(resume.document().type()).isEqualTo("resume");
        assertThat(resume.readingText()).isEqualTo("""
                이력서
                경력
                한빛정보시스템 · 백엔드 개발 · 2021.03 ~ 2023.02
                - 주문 · 결제 서버 개발과 운영
                - 결제 API 응답 시간을 820ms에서 490ms로 줄임
                다온커머스 · 서버 개발 · 2023.03 ~ 재직 중""");
    }

    @Test
    @DisplayName("프로젝트는 소속과 기술 · 도구를 문단으로 그리고, 빈 칸(인원)은 그리지 않는다")
    void rendersProjectWithSkills() {
        ApplicationContent content = new ApplicationContent(List.of(), List.of(
                new Project("결제 API 개편", "한빛정보시스템", "2022.09", "2023.06", "",
                        List.of("결제 승인 흐름을 Kafka 기반 비동기 구조로 개편"), List.of("Java", "Kafka"), null)),
                List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of());

        var portfolio = StructuredDocuments.portfolio(UUID.randomUUID(), content).orElseThrow();

        assertThat(portfolio.readingText()).isEqualTo("""
                포트폴리오
                프로젝트
                결제 API 개편 · 2022.09 ~ 2023.06
                소속: 한빛정보시스템
                - 결제 승인 흐름을 Kafka 기반 비동기 구조로 개편
                기술 · 도구: Java, Kafka""");
        assertThat(StructuredDocuments.resume(UUID.randomUUID(), content, ApplicationFormSpec.defaults())).isEmpty();
        assertThat(StructuredDocuments.coverLetter(UUID.randomUUID(), content)).isEmpty();
    }

    @Test
    @DisplayName("이력서에서 읽은 프로젝트는 이력서의 프로젝트 칸 자리에 그리고, 포트폴리오 · 대화 · 직접 쓴 프로젝트만 포트폴리오에 그린다")
    void resumeProjectsRenderInResume() {
        ApplicationContent content = new ApplicationContent(
                List.of(new Career("한빛정보시스템", null, "2021.03", "2023.02", List.of(),
                        new CardSource(CardSource.Kind.RESUME, List.of(1)))),
                List.of(new Project("주문 서버 이전", null, "2022.01", "2022.06", null, List.of(), List.of(),
                                new CardSource(CardSource.Kind.RESUME, List.of(1))),
                        new Project("결제 API 개편", null, "2022.09", "2023.06", null, List.of(), List.of(),
                                new CardSource(CardSource.Kind.PORTFOLIO, List.of(2, 3))),
                        new Project("사내 스터디 봇", null, null, null, null, List.of(), List.of(),
                                new CardSource(CardSource.Kind.CHAT, List.of())),
                        new Project("개인 블로그", null, null, null, null, List.of(), List.of(), null)),
                List.of(new ApplicationContent.Education("한빛대학교", null, null, null, null, null)),
                List.of(), List.of(), List.of(), List.of(), List.of(), List.of());

        assertThat(StructuredDocuments.resume(UUID.randomUUID(), content, ApplicationFormSpec.defaults())
                .orElseThrow().readingText()).isEqualTo("""
                        이력서
                        경력
                        한빛정보시스템 · 2021.03 ~ 2023.02
                        프로젝트
                        주문 서버 이전 · 2022.01 ~ 2022.06
                        학력
                        한빛대학교""");
        assertThat(StructuredDocuments.portfolio(UUID.randomUUID(), content).orElseThrow().readingText())
                .isEqualTo("""
                        포트폴리오
                        프로젝트
                        결제 API 개편 · 2022.09 ~ 2023.06
                        사내 스터디 봇
                        개인 블로그""");
    }

    @Test
    @DisplayName("문항 답은 문항을 제목으로, 답을 문단으로 그린다")
    void rendersAnswers() {
        ApplicationContent content = new ApplicationContent(List.of(), List.of(), List.of(), List.of(), List.of(), List.of(),
                List.of(),
                List.of(new ApplicationContent.Answer("q1", "지원 동기", "결제 도메인에서 일하고 싶습니다.")), List.of());

        assertThat(StructuredDocuments.coverLetter(UUID.randomUUID(), content).orElseThrow().readingText())
                .isEqualTo("자기소개서\n지원 동기\n결제 도메인에서 일하고 싶습니다.");
    }

    @Test
    @DisplayName("교육, 활동은 학력 다음에 이름, 기관, 기간을 제목으로, 내용을 목록으로 그린다. 포트폴리오에서 온 카드도 이력서에 그린다")
    void rendersActivitiesAfterEducation() {
        ApplicationContent content = new ApplicationContent(List.of(), List.of(),
                List.of(new ApplicationContent.Education("한빛대학교", null, null, null, null, null)),
                List.of(new Activity("가상 백엔드 과정", "가상 교육원", "2025.01", "2025.06",
                                List.of("팀 프로젝트로 주문 API를 만들었습니다."),
                                new CardSource(CardSource.Kind.PORTFOLIO, List.of(2))),
                        new Activity("가상 우수상", null, "2025.08", "2025.08", List.of(), null),
                        new Activity("가상 동아리", null, null, null, List.of(), null)),
                List.of(), List.of(), List.of(), List.of(), List.of());

        List<String> lines = StructuredDocuments.resume(UUID.randomUUID(), content, ApplicationFormSpec.defaults())
                .orElseThrow().readingText().lines().toList();

        assertThat(lines.subList(0, 4)).containsExactly("이력서", "학력", "한빛대학교", "교육, 활동");
        assertThat(lines.get(4)).startsWith("가상 백엔드 과정").contains("가상 교육원", "2025.01 ~ 2025.06");
        assertThat(lines.subList(5, lines.size())).containsExactly("- 팀 프로젝트로 주문 API를 만들었습니다.",
                lines.get(6), "가상 동아리");
        assertThat(lines.get(6)).startsWith("가상 우수상").endsWith("2025.08").doesNotContain("~");
        assertThat(StructuredDocuments.portfolio(UUID.randomUUID(), content)).isEmpty();
    }

    @Test
    @DisplayName("쪽 문서로 낸 포트폴리오는 실제 쪽 번호로 옮기고, 프로젝트 칸은 이력서에 그린다")
    void pageDocumentKeepsItsShapeAndPages() {
        PageDocument pages = new PageDocument(DocumentType.PORTFOLIO, List.of(
                new PageDocument.Page(1, """
                        ## 중복 주문 해결

                        ### 작업 내용

                        주문이 두 번 들어왔습니다.

                        - 키 설계
                            - 주문 번호로 키를 만듦
                        1. 키 확인

                        > **그림 설명**
                        >
                        > 서버가 저장소로 이어지는 흐름도."""),
                new PageDocument.Page(3, """
                        | 지표 | 전 | 후 |
                        | --- | --- | --- |
                        | 지연 | 180ms | 90ms |""")));
        ApplicationContent content = new ApplicationContent(List.of(),
                List.of(new Project("개인 블로그", null, null, null, null, List.of(), List.of(), null)),
                List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of(pages));

        NormalizedDocument portfolio = StructuredDocuments.portfolio(UUID.randomUUID(), content).orElseThrow();

        assertThat(portfolio.document().pageCount()).isEqualTo(3);
        assertThat(portfolio.blocks()).extracting(NormalizedDocument.Block::pages)
                .containsExactly(List.of(1), List.of(3));
        assertThat(portfolio.readingText()).isEqualTo("""
                포트폴리오
                중복 주문 해결
                작업 내용
                주문이 두 번 들어왔습니다.
                - 키 설계
                  - 주문 번호로 키를 만듦
                - 1. 키 확인
                [포트폴리오 1쪽 그림 설명] 서버가 저장소로 이어지는 흐름도.
                지표 | 전 | 후
                지연 | 180ms | 90ms""");
        assertThat(StructuredDocuments.resume(UUID.randomUUID(), content, ApplicationFormSpec.defaults())
                .orElseThrow().readingText()).isEqualTo("이력서\n프로젝트\n개인 블로그");
    }

    @Test
    @DisplayName("지원자가 문법에 맞지 않게 고친 글도 버리지 않고 문단으로 옮긴다")
    void unusualMarkdownStaysAsParagraphs() {
        PageDocument pages = new PageDocument(DocumentType.EXPERIENCE, List.of(new PageDocument.Page(2,
                "#제목처럼 쓴 글\n이어 쓴 글\n\n> 인용한 글\n\n> **그림 설명**\n\n| 한 칸 |\n**굵은 글**")));
        ApplicationContent content = new ApplicationContent(List.of(), List.of(), List.of(), List.of(), List.of(),
                List.of(), List.of(), List.of(), List.of(pages));

        assertThat(StructuredDocuments.experience(UUID.randomUUID(), content).orElseThrow().readingText())
                .isEqualTo("경험기술서\n#제목처럼 쓴 글\n이어 쓴 글\n인용한 글\n한 칸\n**굵은 글**");
    }

    @Test
    @DisplayName("수상은 이름, 기관, 시기를 제목으로 이력서에 그린다")
    void rendersAwards() {
        ApplicationContent content = new ApplicationContent(List.of(), List.of(), List.of(), List.of(),
                List.of(new Award("가상 해커톤 대상", "가상 협회", "2024.05", List.of("주문 챗봇을 만들었습니다."), null)),
                List.of(), List.of(), List.of(), List.of());

        assertThat(StructuredDocuments.resume(UUID.randomUUID(), content, ApplicationFormSpec.defaults())
                .orElseThrow().readingText())
                .isEqualTo("이력서\n수상\n가상 해커톤 대상 · 가상 협회 · 2024.05\n- 주문 챗봇을 만들었습니다.");
    }
}
