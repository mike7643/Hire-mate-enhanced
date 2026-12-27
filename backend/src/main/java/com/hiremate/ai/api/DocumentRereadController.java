package com.hiremate.ai.api;

import com.hiremate.ai.application.DocumentRereads;
import com.hiremate.global.AuthenticatedMember;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** 서류의 글자를 읽지 못한 지원자의 [다시 읽기]. */
@RestController
public class DocumentRereadController {

    private final DocumentRereads rereads;

    public DocumentRereadController(DocumentRereads rereads) {
        this.rereads = rereads;
    }

    /** 글자가 없는 서류의 원본을 다시 읽는다. 읽은 글로 분석까지 끝나면 지원자 목록에 반영된다. */
    @PostMapping("/api/recruitments/{recruitmentId}/applications/{applicationId}/reading")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public void reread(AuthenticatedMember member, @PathVariable UUID recruitmentId,
            @PathVariable UUID applicationId) {
        rereads.request(member.companyId(), recruitmentId, applicationId);
    }
}
