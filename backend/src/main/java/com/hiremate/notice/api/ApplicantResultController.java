package com.hiremate.notice.api;

import com.hiremate.apply.ApplicantSession;
import com.hiremate.notice.AnnouncedResult;
import com.hiremate.notice.NoticeService;
import jakarta.servlet.http.HttpServletRequest;
import java.util.List;
import java.util.UUID;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

/** 지원자가 다시 연 지원서에서 보는 전형 결과. 로그인 없이 쓰는 공개 API이고 지원서를 다시 연 세션만 쓴다. */
@RestController
public class ApplicantResultController {

    private final NoticeService notices;

    public ApplicantResultController(NoticeService notices) {
        this.notices = notices;
    }

    /** 안내 메일을 보낸 전형의 결과. 다시 열지 않았거나 30분이 지났으면 401(APPLICANT_SIGN_IN_REQUIRED)이다. */
    @GetMapping("/api/public/postings/{postingId}/applications/mine/results")
    public List<AnnouncedResult> results(@PathVariable UUID postingId, HttpServletRequest http) {
        return notices.announced(ApplicantSession.signedIn(http, postingId));
    }
}
