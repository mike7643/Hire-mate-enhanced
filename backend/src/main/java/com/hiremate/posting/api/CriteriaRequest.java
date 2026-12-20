package com.hiremate.posting.api;

import com.hiremate.posting.PostingCriteria;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import java.util.List;

/** 담당자가 확인하는 판정 기준. 공고의 자격요건 · 우대사항 줄을 모두 보낸다. */
public record CriteriaRequest(@NotNull List<PostingCriteria.@Valid CriteriaInput> lines) {
}
