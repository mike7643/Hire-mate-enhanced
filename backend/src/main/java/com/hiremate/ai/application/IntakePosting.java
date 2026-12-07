package com.hiremate.ai.application;

import com.hiremate.posting.ApplicationFormSpec;
import java.util.UUID;

/** 지원자가 쓰고 있는 지원서의 공고. 확인 대화가 꺼진 칸과 회사 문항을 알도록 넘긴다. */
public record IntakePosting(UUID postingId, String companyName, String title, boolean blind,
        ApplicationFormSpec form) {
}
