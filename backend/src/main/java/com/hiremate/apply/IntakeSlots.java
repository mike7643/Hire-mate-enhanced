package com.hiremate.apply;

import java.util.List;

/**
 * 지원서를 쓰는 동안 화면, backend, ai가 주고받는 공통 칸. 제출할 지원서(ApplicationContent)와 같은 칸에 카드와 줄 ID,
 * 재직 중 · 진행 중 · 재학 중 표시(current)를 더했다. 끝(end)이 비고 current가 아니면 끝을 아직 모르는 것이다.
 * 파일에서 읽은 카드는 c1, c2 …, 줄은 l1, l2 …이다. 출처는 카드마다 하나이고, 직접 쓰거나 고친 카드는 없다.
 * documents는 쪽마다 문서로 옮긴 포트폴리오, 경험기술서다. 확인 대화에는 보내지 않는다.
 */
public record IntakeSlots(List<Career> careers, List<Project> projects, List<Education> education,
        List<Activity> activities, List<Award> awards, List<Certificate> certificates, List<Language> languages,
        List<PageDocument> documents) {

    public IntakeSlots {
        careers = careers == null ? List.of() : List.copyOf(careers);
        projects = projects == null ? List.of() : List.copyOf(projects);
        education = education == null ? List.of() : List.copyOf(education);
        activities = activities == null ? List.of() : List.copyOf(activities);
        awards = awards == null ? List.of() : List.copyOf(awards);
        certificates = certificates == null ? List.of() : List.copyOf(certificates);
        languages = languages == null ? List.of() : List.copyOf(languages);
        documents = documents == null ? List.of() : List.copyOf(documents);
    }

    /** 빈 칸. */
    public static IntakeSlots empty() {
        return new IntakeSlots(List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of());
    }

    public record Line(String id, String text) {
    }

    public record Career(String id, String company, String role, String start, String end, boolean current,
            List<Line> lines, CardSource source) {
    }

    public record Project(String id, String name, String where, String team, String start, String end,
            boolean current, List<Line> lines, List<String> skills, CardSource source) {
    }

    public record Education(String id, String school, String major, String degree, String start, String end,
            boolean current, CardSource source) {
    }

    public record Activity(String id, String name, String where, String start, String end, boolean current,
            List<Line> lines, CardSource source) {
    }

    public record Award(String id, String name, String where, String date, List<Line> lines, CardSource source) {
    }

    public record Certificate(String id, String name, String date, CardSource source) {
    }

    public record Language(String id, String name, String score, String date, CardSource source) {
    }
}
