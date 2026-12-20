package com.hiremate.apply.domain;

import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

public interface ApplicationDocumentRepository extends JpaRepository<ApplicationDocument, UUID> {

    List<ApplicationDocument> findByApplicationId(UUID applicationId);

    List<ApplicationDocument> findByApplicationIdIn(Collection<UUID> applicationIds);

    @Query("select d.id from ApplicationDocument d where d.applicationId = ?1")
    List<UUID> findIdsByApplicationId(UUID applicationId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select d from ApplicationDocument d where d.id = ?1")
    Optional<ApplicationDocument> findLockedById(UUID documentId);

    @Query("select d.id from ApplicationDocument d where d.normalizationStatus = 'PENDING'"
            + " and d.normalizationUpdatedAt < ?1")
    List<UUID> findPendingNormalizationIds(Instant before);

    @Query("select d.id from ApplicationDocument d where d.indexStatus = 'PENDING'"
            + " and d.indexUpdatedAt < ?1 and d.normalizedDocument is not null")
    List<UUID> findPendingIndexIds(Instant before);

    @Query("select distinct d.applicationId from ApplicationDocument d, JobApplication a where a.id = d.applicationId"
            + " and a.recruitmentId = ?1 and a.companyId = ?2 and lower(d.text) like lower(concat('%', ?3, '%'))")
    List<UUID> searchText(UUID recruitmentId, UUID companyId, String keyword);

    /** 서류에 출신 학교를 다닌 문맥으로 쓴 지원서. */
    @Query("select distinct d.applicationId from ApplicationDocument d, JobApplication a where a.id = d.applicationId"
            + " and a.recruitmentId = ?1 and a.companyId = ?2 and d.schoolMentioned = true")
    List<UUID> findSchoolMentioners(UUID recruitmentId, UUID companyId);

    /** 출신 학교 표시를 아직 채우지 못한 예전 서류. */
    @Query("select d from ApplicationDocument d, JobApplication a where a.id = d.applicationId"
            + " and a.recruitmentId = ?1 and a.companyId = ?2 and d.schoolMentioned is null")
    List<ApplicationDocument> findSchoolUnchecked(UUID recruitmentId, UUID companyId);

    @Query("select d from ApplicationDocument d where d.schoolMentioned is null")
    List<ApplicationDocument> findSchoolUnchecked(Pageable pageable);
}
