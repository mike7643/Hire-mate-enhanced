package com.hiremate.auth.api;

import com.hiremate.activity.AdminRequestService;
import com.hiremate.global.AuthenticatedMember;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * [관리자에게 확인 요청] 버튼. 요청을 저장만 한다. 누가 보냈는지는 세션에서만 읽고 요청 본문에서 받지 않는다.
 * 경로는 역할마다 이미 열려 있는 곳 아래에 둔다. `/api/companies/**`는 HR, `/api/interviewer/**`는 면접관에게만 열려 있다.
 */
@RestController
public class AdminRequestController {

    private final AdminRequestService requests;

    public AdminRequestController(AdminRequestService requests) {
        this.requests = requests;
    }

    @PostMapping("/api/companies/me/admin-requests")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void requestAdmin(AuthenticatedMember member, @Valid @RequestBody AdminRequestBody request) {
        requests.save(member, request.page(), request.errorCode(), request.message());
    }

    /** 면접관 모드의 같은 버튼. */
    @PostMapping("/api/interviewer/admin-requests")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void requestAdminAsInterviewer(AuthenticatedMember member,
            @Valid @RequestBody AdminRequestBody request) {
        requests.save(member, request.page(), request.errorCode(), request.message());
    }

    /** page는 버튼을 누른 화면 경로, errorCode와 message는 화면에 보인 오류의 코드와 문구(없으면 비운다). */
    public record AdminRequestBody(
            @NotBlank @Size(max = AdminRequestService.PAGE_MAX) String page,
            @Schema(nullable = true) @Size(max = AdminRequestService.ERROR_CODE_MAX) String errorCode,
            @Schema(nullable = true) @Size(max = AdminRequestService.MESSAGE_MAX) String message) {
    }
}
