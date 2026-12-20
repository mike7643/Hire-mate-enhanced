package com.hiremate.apply.application;

import com.hiremate.apply.ApplicationService;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** 출신 학교 표시가 생기기 전에 저장한 서류의 표시를 채운다. 남은 서류가 없으면 아무 일도 하지 않는다. */
@Component
class SchoolMentionBackfill {

    private final ApplicationService applications;

    SchoolMentionBackfill(ApplicationService applications) {
        this.applications = applications;
    }

    @Scheduled(initialDelayString = "${hiremate.apply.school-mention-backfill-delay-ms:30000}",
            fixedDelayString = "${hiremate.apply.school-mention-backfill-ms:3600000}")
    void fill() {
        int filled;
        do {
            filled = applications.fillSchoolMentions();
        } while (filled > 0);
    }
}
