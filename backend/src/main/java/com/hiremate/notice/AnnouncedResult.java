package com.hiremate.notice;

import java.time.Instant;

/**
 * 지원자 본인에게 보이는 전형 결과 한 줄. 담당자가 결과를 확정하고 안내 메일을 보낸 전형만 있다.
 * 확정했어도 안내를 보내기 전이거나 발송에 실패한 결과는 넣지 않는다. 분석 결과, 판정, 순서는 주지 않는다.
 * finalPass는 마지막 전형의 합격(최종 합격)이다.
 */
public record AnnouncedResult(int stageSeq, String stageName, NoticeGroup result, boolean finalPass,
        Instant announcedAt) {
}
