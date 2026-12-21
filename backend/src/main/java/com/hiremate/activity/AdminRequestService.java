package com.hiremate.activity;

import com.hiremate.activity.domain.AdminRequest;
import com.hiremate.activity.domain.AdminRequestRepository;
import com.hiremate.global.AuthenticatedMember;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * [관리자에게 확인 요청]을 한 줄씩 저장한다. 저장만 한다. 알림을 보내지 않고, 요청을 읽는 API와 화면도 없다.
 * 화면 경로, 오류 코드, 화면에 보인 오류 문구만 받는다. 지원 문서 본문은 넣지 않는다.
 */
@Service
public class AdminRequestService {

    /** 글 길이 상한. 요청 검증과 admin_requests 표의 열 길이가 같다. */
    public static final int PAGE_MAX = 300;
    public static final int ERROR_CODE_MAX = 50;
    public static final int MESSAGE_MAX = 500;

    private final AdminRequestRepository requests;

    public AdminRequestService(AdminRequestRepository requests) {
        this.requests = requests;
    }

    /** 오류 코드와 오류 문구는 오류 없이 누른 자리(분석 실패 표시 등)에서는 비어 있다. */
    @Transactional
    public void save(AuthenticatedMember member, String page, String errorCode, String message) {
        requests.save(new AdminRequest(member.companyId(), member.memberId(), member.hr() ? "HR" : "INTERVIEWER",
                page, blankToNull(errorCode), blankToNull(message)));
    }

    private static String blankToNull(String text) {
        return text == null || text.isBlank() ? null : text;
    }
}
