package com.hiremate.apply.domain;

import com.hiremate.apply.ReadingStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 제출 전 파일 읽기. PDF 원본은 저장하지 않고 해시와 쪽 수만 둔다. 결과는 JSON 글(IntakeReading)이고, 채운 칸과
 * 물어볼 점 외에 쪽별 파일 글(texts)도 들어 있다. 파일 글은 확인 대화가 파일에서 다시 찾을 때 쓴다. 기록은 제출하거나
 * 시작한 지 {@link #KEEP}이 지나면 통째로 지운다. (V67 마이그레이션 주석은 파일 글을 두기 전에 쓴 것이다.)
 *
 * <p>마감 전에 시작한 읽기가 마감 뒤에 끝나면 끝난 때부터 {@link #GRACE} 동안 늦은 제출을 받는다.
 * 읽기가 {@link #READ_LIMIT} 안에 끝나지 않으면 실패로 본다.
 */
@Entity
@Table(name = "application_readings")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ApplicationReading {

    public static final Duration GRACE = Duration.ofHours(2);
    public static final Duration READ_LIMIT = Duration.ofHours(1);
    public static final Duration KEEP = Duration.ofHours(6);

    @Id
    private UUID id;

    @Column(nullable = false)
    private UUID postingId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private ReadingStatus.Status status;

    private UUID jobId;

    @Column(name = "resume_sha256", length = 64)
    private String resumeSha256;

    @Column(nullable = false)
    private int resumePages;

    @Column(name = "portfolio_sha256", length = 64)
    private String portfolioSha256;

    @Column(nullable = false)
    private int portfolioPages;

    @Column(name = "experience_sha256", length = 64)
    private String experienceSha256;

    @Column(nullable = false)
    private int experiencePages;

    private String result;

    @Column(nullable = false)
    private Instant startedAt;

    private Instant finishedAt;

    public ApplicationReading(UUID postingId, String resumeSha256, int resumePages, String portfolioSha256,
            int portfolioPages, String experienceSha256, int experiencePages, Instant startedAt) {
        this.id = UUID.randomUUID();
        this.postingId = postingId;
        this.status = ReadingStatus.Status.READING;
        this.resumeSha256 = resumeSha256;
        this.resumePages = resumePages;
        this.portfolioSha256 = portfolioSha256;
        this.portfolioPages = portfolioPages;
        this.experienceSha256 = experienceSha256;
        this.experiencePages = experiencePages;
        this.startedAt = startedAt;
    }

    public void queue(UUID jobId) {
        if (status == ReadingStatus.Status.READING) {
            this.jobId = jobId;
        }
    }

    /**
     * 읽는 중이고 맡긴 작업(jobId)의 결과인가. 작업 ID를 기록하기 전에 결과가 먼저 올 수 있어, 기록 전이면 받는다.
     * 읽기 하나에 작업은 하나뿐이다.
     */
    public boolean awaits(UUID jobId) {
        return status == ReadingStatus.Status.READING && (this.jobId == null || this.jobId.equals(jobId));
    }

    public void complete(String result, Instant now) {
        this.status = ReadingStatus.Status.DONE;
        this.result = result;
        this.finishedAt = now;
    }

    public void fail(Instant now) {
        this.status = ReadingStatus.Status.FAILED;
        this.finishedAt = now;
    }

    /** 제한 시간 안에 끝나지 않은 읽기는 실패로 본다. */
    public ReadingStatus.Status statusAt(Instant now) {
        boolean stale = status == ReadingStatus.Status.READING && !now.isBefore(startedAt.plus(READ_LIMIT));
        return stale ? ReadingStatus.Status.FAILED : status;
    }

    /**
     * 늦은 제출을 받는 끝. 마감 전에 시작해 마감 뒤에 끝났고 담당자가 마감하지 않았으면 끝난 때 + GRACE다.
     * 마감 전에 끝났거나 마감 뒤에 시작한 읽기는 연장하지 않는다.
     */
    public Optional<Instant> submitUntil(Instant closeAt, Instant closedAt) {
        if (closedAt != null || finishedAt == null || !startedAt.isBefore(closeAt) || !finishedAt.isAfter(closeAt)) {
            return Optional.empty();
        }
        return Optional.of(finishedAt.plus(GRACE));
    }

    /** 이 읽기 때문에 공고의 자동 마감을 미뤄야 하는가. 마감 전에 시작해 아직 읽는 중이거나 늦은 제출을 받는 동안이다. */
    public boolean holdsClose(Instant closeAt, Instant now) {
        if (!startedAt.isBefore(closeAt)) {
            return false;
        }
        if (statusAt(now) == ReadingStatus.Status.READING) {
            return true;
        }
        return submitUntil(closeAt, null).filter(until -> !now.isAfter(until)).isPresent();
    }

    /** 올린 파일이 읽은 파일과 같은가. 해시가 없는 쪽은 파일이 없었다는 뜻이다. */
    public boolean sameFiles(String resumeSha256, String portfolioSha256, String experienceSha256) {
        return Objects.equals(this.resumeSha256, resumeSha256) && Objects.equals(this.portfolioSha256, portfolioSha256)
                && Objects.equals(this.experienceSha256, experienceSha256);
    }
}
