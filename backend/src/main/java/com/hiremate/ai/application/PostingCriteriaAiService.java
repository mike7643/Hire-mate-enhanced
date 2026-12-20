package com.hiremate.ai.application;

import com.hiremate.posting.PostingCriteria;
import com.hiremate.posting.PostingService;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

/**
 * 평가 기준 확인 화면의 AI 초안. 아직 기준이 없는 공고 줄만 묻고 초안으로 남긴다. 확인은 담당자가 한다.
 * 게시한 공고나 물을 줄이 없는 공고면 AI를 부르지 않는다.
 */
@Service
public class PostingCriteriaAiService {

    private final PostingService postings;
    private final CandidateAnalyst analyst;

    public PostingCriteriaAiService(PostingService postings, CandidateAnalyst analyst) {
        this.postings = postings;
        this.analyst = analyst;
    }

    public PostingCriteria.CriteriaView draft(UUID companyId, UUID recruitmentId) {
        List<PostingCriteria.CriteriaTarget> targets = postings.criteriaToDraft(companyId, recruitmentId);
        if (targets.isEmpty()) {
            return postings.criteria(companyId, recruitmentId);
        }
        RubricDrafts drafts = analyst.rubric(postings.draftContext(companyId, recruitmentId).content(), targets);
        return postings.saveCriteriaDrafts(companyId, recruitmentId, drafts.items());
    }
}
