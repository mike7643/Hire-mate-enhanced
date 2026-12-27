package com.hiremate.apply.domain;

import com.hiremate.apply.AnalysisStatus;
import com.hiremate.apply.ApplicationAnalysis;
import com.hiremate.apply.ApplicationContent;
import com.hiremate.apply.CriterionMark;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Duration;
import java.time.Instant;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "applications")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class JobApplication {

    @Id
    private UUID id;

    @Column(nullable = false)
    private UUID recruitmentId;

    @Column(nullable = false)
    private UUID companyId;

    @Column(nullable = false)
    private UUID postingId;

    @Column(nullable = false)
    private int applicationNo;

    @Column(nullable = false, length = 100)
    private String name;

    @Column(nullable = false, length = 254)
    private String email;

    @Column(nullable = false, length = 30)
    private String phone;

    private String certificates;

    private UUID photoFileId;

    /** 지원자가 지원서를 조회하고 고칠 때 쓰는 비밀번호의 해시. 공통 칸 지원서만 있다 */
    private String passwordHash;

    /** 지원서를 다시 열 때 연달아 틀린 횟수. 맞히거나 잠그면 0으로 돌린다 */
    @Column(nullable = false)
    private int lookupFailures;

    /** 연달아 틀려 지원서를 다시 열 수 없는 시각까지 */
    private Instant lookupLockedUntil;

    /** 지원자가 마감 전에 지원서를 마지막으로 고친 시각. 고친 적이 없으면 null이다 */
    private Instant revisedAt;

    /** 공통 칸 지원서. 지원서 구성이 없는 공고의 PDF 지원서는 null이다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(columnDefinition = "jsonb")
    private ApplicationContent content;

    @Column(nullable = false)
    private boolean consentPrivacy;

    @Column(nullable = false)
    private boolean consentAi;

    @Column(nullable = false)
    private Instant submittedAt;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private AnalysisStatus analysisStatus;

    private Integer careerYears;

    private String lastCompany;

    /** 평가에 쓴 평가 기준 버전. */
    private String criteriaVersion;

    /** 채우지 못한 자격요건의 짧은 표시. 줄바꿈으로 나눈다. */
    @Column(nullable = false)
    private String qualificationShortfalls = "";

    private Instant analyzedAt;

    /** 평가 항목별 판정. 한 줄에 "Q-01=MET"처럼 하나씩 둔다. */
    @Column(nullable = false)
    private String criterionMarks = "";

    /** 상으로 판정한 인재상 제목. 줄바꿈으로 나눈다. */
    @Column(nullable = false)
    private String highTalents = "";

    /** 중으로 판정한 인재상 제목. 줄바꿈으로 나눈다. */
    @Column(nullable = false)
    private String midTalents = "";

    public JobApplication(UUID recruitmentId, UUID companyId, UUID postingId, int applicationNo, String name,
            String email, String phone, String certificates) {
        this.id = UUID.randomUUID();
        this.recruitmentId = recruitmentId;
        this.companyId = companyId;
        this.postingId = postingId;
        this.applicationNo = applicationNo;
        this.name = name;
        this.email = email;
        this.phone = phone;
        this.certificates = certificates;
        this.consentPrivacy = true;
        this.consentAi = true;
        this.submittedAt = Instant.now();
        this.analysisStatus = AnalysisStatus.PENDING;
    }

    public void setContent(ApplicationContent content) {
        this.content = content;
    }

    public void setPhotoFileId(UUID photoFileId) {
        this.photoFileId = photoFileId;
    }

    public void setPasswordHash(String passwordHash) {
        this.passwordHash = passwordHash;
    }

    /** 지원서를 다시 열 수 없게 잠겨 있는가. */
    public boolean lookupLocked(Instant now) {
        return lookupLockedUntil != null && now.isBefore(lookupLockedUntil);
    }

    /** 비밀번호를 틀렸다. maxFailures번 연달아 틀리면 lockFor 동안 잠근다. */
    public void recordLookupFailure(Instant now, int maxFailures, Duration lockFor) {
        lookupFailures++;
        if (lookupFailures >= maxFailures) {
            lookupFailures = 0;
            lookupLockedUntil = now.plus(lockFor);
        }
    }

    public void clearLookupFailures() {
        lookupFailures = 0;
        lookupLockedUntil = null;
    }

    /**
     * 지원자가 마감 전에 공통 칸 지원서를 고쳤다. 다시 분석하도록 분석 대기로 두고, 지난 분석 결과는 새 결과가 올 때까지 그대로
     * 둔다. 전형 결과 같은 업무 상태는 바꾸지 않는다.
     */
    public void revise(ApplicationContent content, String certificates) {
        this.content = content;
        this.certificates = certificates;
        this.revisedAt = Instant.now();
        this.analysisStatus = AnalysisStatus.PENDING;
    }

    public void recordAnalysis(ApplicationAnalysis analysis) {
        this.careerYears = analysis.careerYears();
        this.lastCompany = analysis.lastCompany();
        this.criteriaVersion = analysis.criteriaVersion();
        this.qualificationShortfalls = analysis.shortfalls().stream().map(String::strip)
                .filter(text -> !text.isEmpty()).collect(Collectors.joining("\n"));
        this.criterionMarks = analysis.criterionMarks().entrySet().stream()
                .map(entry -> entry.getKey().strip() + "=" + entry.getValue().name())
                .collect(Collectors.joining("\n"));
        this.analysisStatus = AnalysisStatus.DONE;
        this.analyzedAt = Instant.now();
    }

    public List<String> shortfalls() {
        return lines(qualificationShortfalls);
    }

    public Map<String, CriterionMark> criterionMarks() {
        return marks(criterionMarks);
    }

    public List<String> highTalents() {
        return lines(highTalents);
    }

    public List<String> midTalents() {
        return lines(midTalents);
    }

    /** 줄바꿈으로 이어 저장한 값을 나눈다. */
    public static List<String> lines(String stored) {
        return stored.isEmpty() ? List.of() : List.of(stored.split("\n"));
    }

    /** "Q-01=MET"처럼 한 줄에 하나씩 저장한 판정을 나눈다. */
    public static Map<String, CriterionMark> marks(String stored) {
        Map<String, CriterionMark> marks = new LinkedHashMap<>();
        Arrays.stream(stored.split("\n")).map(line -> line.split("=", 2)).filter(pair -> pair.length == 2)
                .forEach(pair -> marks.put(pair[0], CriterionMark.valueOf(pair[1])));
        return marks;
    }

    /** 인재상 판정 결과. 판정할 때마다 통째로 바꾼다. */
    public void recordTalents(List<String> high, List<String> mid) {
        this.highTalents = joined(high);
        this.midTalents = joined(mid);
    }

    private static String joined(List<String> titles) {
        return titles.stream().map(String::strip).filter(text -> !text.isEmpty()).collect(Collectors.joining("\n"));
    }

    public void markAnalysisFailed() {
        this.analysisStatus = AnalysisStatus.FAILED;
    }

    /** 분석을 다시 맡긴다. 지난 분석 결과는 새 결과가 올 때까지 그대로 둔다. */
    public void requestAnalysis() {
        this.analysisStatus = AnalysisStatus.PENDING;
    }

    /** 서류를 다시 읽지 못해 새로 분석할 것이 없다. 맡기기 전의 끝난 분석으로 돌아간다. */
    public void keepAnalysis() {
        if (analysisStatus == AnalysisStatus.PENDING) {
            this.analysisStatus = AnalysisStatus.DONE;
        }
    }
}
