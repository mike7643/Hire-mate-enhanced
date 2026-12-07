package com.hiremate.posting;

import java.time.Instant;

/**
 * 지원서를 받을 공고와 접수 기간. 접수 중이 아니어도 돌려준다. 마감 뒤 늦은 제출을 받을지는 지원 접수가 정한다.
 *
 * @param closedAt 마감한 때. 담당자가 마감했거나 자동 마감이 지났으면 있고, 아니면 null이다
 */
public record ApplicationWindow(ApplicationTarget target, PublicPostingView.State state, Instant closeAt,
        Instant closedAt) {
}
