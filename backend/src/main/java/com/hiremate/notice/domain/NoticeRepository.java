package com.hiremate.notice.domain;

import com.hiremate.notice.NoticeGroup;
import com.hiremate.notice.NoticeStatus;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface NoticeRepository extends JpaRepository<Notice, UUID> {

    List<Notice> findByStageIdAndCompanyIdOrderByGroupTypeDesc(UUID stageId, UUID companyId);

    Optional<Notice> findByStageIdAndCompanyIdAndGroupType(UUID stageId, UUID companyId, NoticeGroup groupType);

    List<Notice> findByStatusAndUpdatedAtBefore(NoticeStatus status, Instant cutoff);

    /** 발송을 맡는다. 초안이거나 일부 실패인 안내만 보내는 중으로 바꾼다. 바꿨으면 1이다. */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("update Notice n set n.status = :sending, n.sentBy = :memberId, n.updatedAt = :now"
            + " where n.id = :id and n.status in :from")
    int claim(@Param("id") UUID id, @Param("memberId") UUID memberId, @Param("now") Instant now,
            @Param("sending") NoticeStatus sending, @Param("from") List<NoticeStatus> from);

    /** 보내는 중인 안내의 지금까지 보낸 수와 실패한 수. updatedAt은 발송이 살아 있다는 표시다. */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("update Notice n set n.sentCount = :sent, n.failedCount = :failed, n.updatedAt = :now"
            + " where n.id = :id and n.status = :sending")
    int progress(@Param("id") UUID id, @Param("sent") int sent, @Param("failed") int failed,
            @Param("now") Instant now, @Param("sending") NoticeStatus sending);

    /** 멈춘 발송을 다시 맡는다. 그사이 다른 쪽이 맡았으면 0이다. */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("update Notice n set n.updatedAt = :now"
            + " where n.id = :id and n.status = :sending and n.updatedAt < :cutoff")
    int reclaim(@Param("id") UUID id, @Param("now") Instant now, @Param("cutoff") Instant cutoff,
            @Param("sending") NoticeStatus sending);
}
