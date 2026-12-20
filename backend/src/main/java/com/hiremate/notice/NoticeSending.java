package com.hiremate.notice;

import com.hiremate.mail.MailResult;
import com.hiremate.mail.MailService;
import java.time.Duration;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * 안내 메일 발송 (FR-29). 메일을 요청의 트랜잭션 밖, 다른 스레드에서 한 통씩 보내고 한 통마다 결과를 저장한다. 받는 사람이
 * 많아도 요청이 시간 한도를 넘지 않고, 중간에 멈춰도 보낸 지원자에게 다시 보내지 않는다. 발송은 HR의 요청으로만 시작한다.
 */
@Component
public class NoticeSending {

    /** 보내는 중인 안내가 이 시간 동안 결과를 하나도 저장하지 않으면 멈춘 것으로 보고 이어서 보낸다. */
    static final Duration STALE = Duration.ofMinutes(5);

    private static final Logger log = LoggerFactory.getLogger(NoticeSending.class);

    private final NoticeService notices;
    private final MailService mail;
    private final ExecutorService executor;
    private final Duration wait;

    public NoticeSending(NoticeService notices, MailService mail,
            @Qualifier("noticeExecutor") ExecutorService executor,
            @Value("${hiremate.notice.send-wait:10s}") Duration wait) {
        this.notices = notices;
        this.mail = mail;
        this.executor = executor;
        this.wait = wait;
    }

    /**
     * 발송을 시작하고 잠깐 기다린다. 받는 사람이 적으면 그 안에 끝나 결과를 바로 돌려준다. 아직 보내는 중이면 SENDING인
     * 안내를 돌려주고 발송은 뒤에서 이어진다. 이미 다 보냈거나 다른 요청이 보내는 중이면 지금 상태만 돌려준다.
     */
    public NoticeView send(UUID companyId, UUID stageId, NoticeGroup group, UUID memberId) {
        Optional<UUID> claimed = notices.startSending(companyId, stageId, group, memberId);
        if (claimed.isPresent()) {
            UUID noticeId = claimed.get();
            Future<?> running = executor.submit(() -> deliver(noticeId));
            try {
                running.get(wait.toMillis(), TimeUnit.MILLISECONDS);
            } catch (TimeoutException | ExecutionException exception) {
                log.debug("Notice {} is still being sent.", noticeId);
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
            }
        }
        return notices.view(companyId, stageId, group);
    }

    /** 서버가 꺼졌거나 오류로 멈춘 발송을 이어서 보낸다. 이미 보낸 지원자는 건너뛴다. */
    @Scheduled(fixedDelayString = "${hiremate.notice.recover-ms:60000}")
    void recover() {
        for (UUID noticeId : notices.reclaimStale(Instant.now().minus(STALE))) {
            log.warn("Resuming a stopped notice sending: {}", noticeId);
            executor.submit(() -> deliver(noticeId));
        }
    }

    private void deliver(UUID noticeId) {
        try {
            NoticeService.Sending sending = notices.prepare(noticeId);
            int sent = sending.alreadySent();
            int failed = 0;
            for (NoticeService.Outgoing outgoing : sending.outgoing()) {
                MailResult result = mail.send(outgoing.email(), outgoing.subject(), outgoing.content(),
                        sending.brand());
                if (result.sent()) {
                    sent++;
                } else {
                    failed++;
                }
                notices.recordDelivery(noticeId, outgoing, result, sent, failed);
            }
            notices.finishSending(noticeId, sent, failed);
        } catch (RuntimeException exception) {
            // 보내는 중으로 남는다. recover가 STALE 뒤에 이어서 보낸다
            log.error("Notice sending stopped: {}", noticeId, exception);
        }
    }
}
