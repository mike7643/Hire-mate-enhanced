package com.hiremate.apply;

import java.util.List;

/**
 * 지원서 카드 하나의 출처. 파일을 읽어 채운 카드는 그 파일과 쪽, 지원서 작성 중 대화로 채운 카드는 CHAT이다.
 * 지원자가 직접 쓰거나 고친 카드는 출처가 없다(null). 출처는 카드마다 하나다.
 */
public record CardSource(Kind kind, List<Integer> pages) {

    public enum Kind {
        RESUME, PORTFOLIO, EXPERIENCE, CHAT
    }
}
