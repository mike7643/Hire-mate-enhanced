package com.hiremate.posting;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;

/**
 * 회사 문항이 지원자에게 물을 수 없는 개인 조건(채용절차법 제4조의3, AGENTS.md 규칙 6)을 묻는지 본다.
 * StubRootAgent.BLOCKED를 바탕으로 하되 "장애 대응", "API 키" 같은 직무 표현은 막지 않게 좁혔다.
 * 주제와 낱말은 frontend features/posting/questionGuard.ts와 같다.
 */
final class QuestionGuard {

    private static final Map<String, Pattern> TOPICS = new LinkedHashMap<>();

    static {
        TOPICS.put("나이", Pattern.compile("나이|연령|생년|몇\\s*살|\\d+\\s*살|\\d+\\s*세(?!대)"));
        TOPICS.put("성별", Pattern.compile("성별|남성|여성|남자|여자"));
        TOPICS.put("혼인 여부", Pattern.compile("결혼|혼인|기혼|미혼|배우자|자녀|임신|출산"));
        TOPICS.put("출신 지역", Pattern.compile("출신\\s*(지역|지)|고향|본적|출생지|태어난\\s*곳"));
        TOPICS.put("신체 조건", Pattern.compile(
                "(?<![A-Za-z]\\s?)키\\s*(가|는|와|및|,)|신장|몸무게|체중|외모|용모|신체|장애\\s*(여부|유무|등급)"));
        TOPICS.put("가족 · 재산", Pattern.compile("가족|부모|형제|자매|재산|자가\\s*(주택|여부|소유)|주택\\s*소유|전세|월세"));
    }

    private QuestionGuard() {
    }

    /** 문항이 묻는 개인 조건의 주제 이름. 직무 문항이면 비어 있다. */
    static Optional<String> blockedTopic(String text) {
        if (text == null) {
            return Optional.empty();
        }
        return TOPICS.entrySet().stream()
                .filter(topic -> topic.getValue().matcher(text).find())
                .map(Map.Entry::getKey)
                .findFirst();
    }
}
