package com.hiremate.ai.application;

import com.hiremate.posting.PostingCriteria;
import java.util.List;

/**
 * 공고 줄들의 판정 기준 초안 (CandidateAnalyst.rubric). 초안을 쓰지 못한 줄은 빠져 있다.
 * 담당자가 보고 고친 뒤 확인해야 판정에 쓴다.
 */
public record RubricDrafts(List<PostingCriteria.CriteriaDraft> items) {

    public RubricDrafts {
        items = items == null ? List.of() : List.copyOf(items);
    }
}
