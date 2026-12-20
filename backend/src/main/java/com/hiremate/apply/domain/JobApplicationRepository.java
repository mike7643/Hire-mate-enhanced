package com.hiremate.apply.domain;

import com.hiremate.apply.AnalysisStatus;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface JobApplicationRepository extends JpaRepository<JobApplication, UUID> {

    Optional<JobApplication> findByIdAndCompanyId(UUID id, UUID companyId);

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
