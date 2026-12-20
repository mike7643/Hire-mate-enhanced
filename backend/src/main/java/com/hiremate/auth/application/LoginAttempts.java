package com.hiremate.auth.application;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.HexFormat;
import java.util.Locale;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

/**
 * 로그인 시도 제한. 같은 이메일을 같은 IP에서 5번 시도하고 모두 틀리면, 마지막 시도부터 15분 동안 그 IP에서는 그 이메일로
 * 로그인하지 못한다. 이메일만으로 잠그지 않으므로 다른 사람이 일부러 틀려서 계정 주인을 막지 못한다. 없는 이메일도 똑같이
 * 세어, 잠김으로 계정이 있는지 알 수 없다. 횟수는 Redis에 두고 시간이 지나면 사라진다.
 */
@Component
public class LoginAttempts {

    static final int MAX_ATTEMPTS = 5;
    static final Duration LOCK = Duration.ofMinutes(15);
    private static final String PREFIX = "hiremate:login-attempts:";

    private final StringRedisTemplate redis;

    public LoginAttempts(StringRedisTemplate redis) {
        this.redis = redis;
    }

    /**
     * 시도 하나를 센다. 이번 시도를 받아도 되면 true다. 먼저 세고 나서 확인하므로 동시에 여러 번 보내도 한도를 넘지 못한다.
     */
    public boolean allow(String email, String address) {
        String key = key(email, address);
        Long count = redis.opsForValue().increment(key);
        if (count == null || count > MAX_ATTEMPTS) {
            Long ttl = redis.getExpire(key);
            if (ttl != null && ttl < 0) {
                redis.expire(key, LOCK);
            }
            return count != null && count <= MAX_ATTEMPTS;
        }
        redis.expire(key, LOCK);
        return true;
    }

    /** 로그인에 성공하면 센 횟수를 지운다. */
    public void reset(String email, String address) {
        redis.delete(key(email, address));
    }

    private static String key(String email, String address) {
        String normalized = email.trim().toLowerCase(Locale.ROOT);
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(normalized.getBytes(StandardCharsets.UTF_8));
            return PREFIX + HexFormat.of().formatHex(hash) + ":" + address;
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException(exception);
        }
    }
}
