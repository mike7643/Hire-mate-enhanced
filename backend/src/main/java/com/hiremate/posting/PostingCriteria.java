package com.hiremate.posting;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.ArrayList;
import java.util.List;

/**
 * 공고 줄마다 담당자가 확인하는 서류 판정 기준. 작성 중에 AI가 초안을 쓰고, 담당자가 고쳐서 확인해야 게시할 수 있다.
 * 게시하면 공고와 함께 잠겨 모든 지원자를 같은 기준으로 판정한다 (PostingRubric). 지원자에게는 보여 주지 않는다.
 *
 * <p>줄은 영역과 줄 글로 짝짓는다. 공고에서 줄을 고치면 그 줄의 기준은 없는 것으로 보고 다시 확인을 받는다.
 */
public record PostingCriteria(List<Line> lines) {

    /** 판정 기준 글 한 칸의 최대 길이. */
    public static final int MAX_RULE = 500;

    public static final PostingCriteria NONE = new PostingCriteria(List.of());

    public PostingCriteria {
        lines = lines == null ? List.of() : List.copyOf(lines);
    }

    /**
     * 줄 하나의 판정 기준.
     *
     * @param partial 부분 충족 기준. 복합 경험형(COMPOSITE)에만 있다
     * @param confirm AI 초안이 고른 해석 가운데 담당자가 확정할 점. 없으면 빈 글이다
     * @param blocked 채용 판단에 쓰면 안 되는 조건이라 초안을 쓰지 않은 줄. 판정하지 않는다
     * @param confirmed 담당자가 확인했다. false면 AI 초안이다
     */
    public record Line(ScreeningRubric.Category category, String text, ScreeningRubric.CriterionType criterionType,
            String met, @Schema(nullable = true) String partial, String unmet, String confirm, boolean blocked,
            boolean confirmed) {
    }

    /** 화면에 보이는 기준. 공고의 줄 순서(자격요건, 우대사항)다. */
    public record CriteriaView(boolean locked, boolean confirmed, List<CriteriaLineView> lines) {
    }

    /**
     * @param required 서류 필수 조건으로 표시한 줄
     * @param drafted 초안이나 확인한 기준이 있다. false면 나머지 값은 비어 있다
     */
    public record CriteriaLineView(ScreeningRubric.Category category, String text, boolean required, boolean drafted,
            ScreeningRubric.CriterionType criterionType, String met, @Schema(nullable = true) String partial,
            String unmet, String confirm, boolean blocked, boolean confirmed) {
    }

    /** 담당자가 확인하며 보내는 줄 하나. */
    public record CriteriaInput(@NotNull ScreeningRubric.Category category, @NotBlank String text,
            @NotNull ScreeningRubric.CriterionType criterionType, @NotNull @Size(max = MAX_RULE) String met,
            @Schema(nullable = true) @Size(max = MAX_RULE) String partial,
            @NotNull @Size(max = MAX_RULE) String unmet) {
    }

    /** AI가 쓴 줄 하나의 초안. */
    public record CriteriaDraft(ScreeningRubric.Category category, String text,
            ScreeningRubric.CriterionType criterionType, String met, @Schema(nullable = true) String partial,
            String unmet, String confirm, boolean blocked) {
    }

    /** 줄 글은 공백 차이를 무시하고 짝짓는다 (PostingRubric과 같다). */
    static String key(ScreeningRubric.Category category, String text) {
        return category + ":" + text.replaceAll("\\s+", "");
    }

    Line find(ScreeningRubric.Category category, String text) {
        String key = key(category, text);
        return lines.stream().filter(line -> key(line.category(), line.text()).equals(key)).findFirst().orElse(null);
    }

    /** 공고의 모든 줄을 담당자가 확인했는지. 줄이 없는 공고는 확인할 것이 없다. */
    boolean confirmedFor(PostingContent content) {
        return targets(content).stream().allMatch(target -> {
            Line line = find(target.category(), target.text());
            return line != null && line.confirmed();
        });
    }

    CriteriaView view(PostingContent content, RequiredCriteria required, boolean locked) {
        RequiredCriteria marked = required.within(content);
        List<CriteriaLineView> views = new ArrayList<>();
        for (CriteriaTarget target : targets(content)) {
            Line line = find(target.category(), target.text());
            boolean must = (target.category() == ScreeningRubric.Category.QUALIFICATION
                    ? marked.qualifications() : marked.preferred()).contains(target.text());
            views.add(line == null
                    ? new CriteriaLineView(target.category(), target.text(), must, false,
                            ScreeningRubric.CriterionType.SINGLE, "", null, "", "", false, false)
                    : new CriteriaLineView(target.category(), target.text(), must, true, line.criterionType(),
                            line.met(), line.partial(), line.unmet(), line.confirm(), line.blocked(),
                            line.confirmed()));
        }
        return new CriteriaView(locked, confirmedFor(content), views);
    }

    /** 공고의 자격요건 · 우대사항 줄. 같은 줄은 하나만 둔다. */
    static List<CriteriaTarget> targets(PostingContent content) {
        List<CriteriaTarget> targets = new ArrayList<>();
        List<String> seen = new ArrayList<>();
        add(targets, seen, ScreeningRubric.Category.QUALIFICATION, content.qualifications());
        add(targets, seen, ScreeningRubric.Category.PREFERENCE, content.preferred());
        return targets;
    }

    private static void add(List<CriteriaTarget> targets, List<String> seen, ScreeningRubric.Category category,
            List<String> texts) {
        for (String text : texts) {
            String key = key(category, text);
            if (!text.isBlank() && !seen.contains(key)) {
                seen.add(key);
                targets.add(new CriteriaTarget(category, text));
            }
        }
    }

    /** 기준을 정할 공고 줄. */
    public record CriteriaTarget(ScreeningRubric.Category category, String text) {
    }
}
