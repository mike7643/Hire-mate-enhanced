package com.hiremate.apply.domain;

import com.hiremate.apply.AnalysisStatus;
import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

public interface JobApplicationRepository extends JpaRepository<JobApplication, UUID> {

    Optional<JobApplication> findByIdAndCompanyId(UUID id, UUID companyId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select a from JobApplication a where a.id = ?1 and a.companyId = ?2")
    Optional<JobApplication> findLockedByIdAndCompanyId(UUID id, UUID companyId);

    /**
     * 서류의 글자를 하나도 읽지 못한 지원서. 분석이 끝났고, 원본 파일이 있는데 본문이 있는 서류가 하나도 없다. 못 읽음은 여기서만
     * 정한다. ai 서버도 본문이 있는 서류가 하나도 없으면 판정하지 않는다. 본문은 앞뒤 공백 없이 저장하므로 빈 글만 본다.
     */
    @Query("select a.id from JobApplication a where a.id in ?1 and a.analysisStatus = 'DONE'"
            + " and exists (select d.id from ApplicationDocument d where d.applicationId = a.id"
            + " and d.fileId is not null and d.type <> 'CERTIFICATE')"
            + " and not exists (select d.id from ApplicationDocument d where d.applicationId = a.id and d.text <> '')")
    Set<UUID> findUnreadable(Collection<UUID> ids);

    boolean existsByRecruitmentIdAndEmail(UUID recruitmentId, String email);

    Optional<JobApplication> findByPostingIdAndEmail(UUID postingId, String email);

    Page<JobApplication> findByRecruitmentIdAndCompanyIdOrderBySubmittedAtDesc(UUID recruitmentId, UUID companyId,
            Pageable pageable);

    List<JobApplication> findByRecruitmentIdAndCompanyId(UUID recruitmentId, UUID companyId);

    @Query("select new com.hiremate.apply.domain.ApplicantSummary(a.id, a.recruitmentId, a.applicationNo, a.name,"
            + " a.email, a.careerYears, a.lastCompany, a.qualificationShortfalls, a.analysisStatus, a.submittedAt,"
            + " a.criterionMarks, a.highTalents, a.midTalents)"
            + " from JobApplication a where a.recruitmentId = ?1 and a.companyId = ?2")
    List<ApplicantSummary> findSummaries(UUID recruitmentId, UUID companyId);

    List<JobApplication> findByIdInAndCompanyId(List<UUID> ids, UUID companyId);

    long countByRecruitmentIdAndCompanyId(UUID recruitmentId, UUID companyId);

    List<JobApplication> findByAnalysisStatusAndSubmittedAtBefore(AnalysisStatus status, Instant submittedBefore);

    /**
     * 이 트랜잭션이 끝날 때까지 같은 채용의 접수를 한 줄로 세운다. 이메일 중복 확인과 지원번호 매기기가 동시에 들어온
     * 접수와 엇갈리지 않게 한다. 다른 채용의 접수는 기다리지 않는다.
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtextextended(cast(?1 as text), 0))", nativeQuery = true)
    int lockSubmissions(UUID recruitmentId);

    @Query("select coalesce(max(a.applicationNo), 0) from JobApplication a where a.recruitmentId = ?1")
    int maxApplicationNo(UUID recruitmentId);
}
