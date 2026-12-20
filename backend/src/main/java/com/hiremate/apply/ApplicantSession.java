package com.hiremate.apply;

import com.hiremate.global.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpSession;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.springframework.http.HttpStatus;

/**
 * 지원자가 이메일과 비밀번호로 다시 연 지원서를 세션에 30분 동안 기억한다. 공고마다 따로 기억한다.
 * 지원자 본인에게만 보이는 공개 API(지원서 다시 열기, 안내받은 전형 결과)가 함께 쓴다.
 */
public final class ApplicantSession {

    private static final Duration KEPT = Duration.ofMinutes(30);

    private ApplicantSession() {
    }

    /** 맞게 다시 연 지원서를 기억한다. 세션 ID를 바꿔 로그인 전 세션을 이어 쓰지 못하게 한다. */
    public static void remember(HttpServletRequest http, UUID postingId, UUID applicationId) {
        http.getSession(true);
        http.changeSessionId();
        http.getSession().setAttribute(key(postingId),
                applicationId + " " + Instant.now().plus(KEPT).getEpochSecond());
    }

    /** 다시 연 지원서 ID. 다시 열지 않았거나 30분이 지났으면 401(APPLICANT_SIGN_IN_REQUIRED)이다. */
    public static UUID signedIn(HttpServletRequest http, UUID postingId) {
        HttpSession session = http.getSession(false);
        Object value = session == null ? null : session.getAttribute(key(postingId));
        if (value instanceof String remembered) {
            UUID applicationId = remembered(remembered);
            if (applicationId != null) {
                return applicationId;
            }
            session.removeAttribute(key(postingId));
        }
        throw new ApiException(HttpStatus.UNAUTHORIZED, "APPLICANT_SIGN_IN_REQUIRED",
                "Sign in with the email and password of the application.");
    }

    /** 같은 기기를 다른 사람이 쓸 때를 위해 세션에서 지운다. */
    public static void forget(HttpServletRequest http, UUID postingId) {
        HttpSession session = http.getSession(false);
        if (session != null) {
            session.removeAttribute(key(postingId));
        }
    }

    /** "지원서ID 만료초" 값의 지원서 ID. 시간이 지났거나 읽을 수 없으면 null이다. */
    private static UUID remembered(String value) {
        String[] parts = value.split(" ", 2);
        try {
            return parts.length == 2 && Instant.now().getEpochSecond() < Long.parseLong(parts[1])
                    ? UUID.fromString(parts[0]) : null;
        } catch (IllegalArgumentException exception) {
            return null;
        }
    }

    private static String key(UUID postingId) {
        return "hiremate.applicant." + postingId;
    }
}
