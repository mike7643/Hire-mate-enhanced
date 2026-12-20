package com.hiremate.ai.api;

import com.hiremate.ai.application.PostingCriteriaAiService;
import com.hiremate.global.AuthenticatedMember;
import com.hiremate.posting.PostingCriteria;
import java.util.UUID;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;

/** 평가 기준 확인 화면의 [AI 초안 받기]. 초안은 담당자가 확인해야 판정에 쓴다. */
@RestController
public class PostingCriteriaAiController {

    private final PostingCriteriaAiService service;

    public PostingCriteriaAiController(PostingCriteriaAiService service) {
        this.service = service;
    }

    @PostMapping("/api/recruitments/{recruitmentId}/posting/criteria/draft")
    public PostingCriteria.CriteriaView draft(AuthenticatedMember member, @PathVariable UUID recruitmentId) {
        return service.draft(member.companyId(), recruitmentId);
    }
}
