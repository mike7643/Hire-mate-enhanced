package com.hiremate.apply.domain;

import com.hiremate.apply.DocumentNormalizationStatus;
import com.hiremate.apply.NormalizedDocument;
import com.hiremate.posting.BlindMask;
import com.hiremate.posting.DocumentType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "application_documents")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ApplicationDocument {

    @Id
    private UUID id;

    @Column(nullable = false)
    private UUID applicationId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private DocumentType type;

    /** 원본 파일. 공통 칸 지원서의 서류는 원본이 없을 수 있다. */
    private UUID fileId;

    @Column(nullable = false)
    private String fileName;

    @Column(nullable = false)
    private long sizeBytes;

    /** PDF에서 추출한 본문. 추출하지 못하면 빈 문자열이다. */
    @Column(nullable = false)
    private String text;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(columnDefinition = "jsonb")
    private NormalizedDocument normalizedDocument;

    @Column(nullable = false)
    private int revision = 1;

    @Enumerated(EnumType.STRING)
    @Column(length = 20)
    private DocumentNormalizationStatus indexStatus;

    private UUID indexJobId;

    @Column(nullable = false)
    private Instant indexUpdatedAt = Instant.now();

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private DocumentNormalizationStatus normalizationStatus = DocumentNormalizationStatus.PENDING;

    private UUID normalizationJobId;

    @Column(nullable = false)
    private Instant normalizationUpdatedAt = Instant.now();

    /**
     * 본문에 출신 학교를 다닌 문맥으로 썼는가. 본문이 바뀔 때마다 다시 본다. 이 표시가 생기기 전의 서류는 null이다.
     * 블라인드 채용의 본문만 학교 이름을 가려 저장하므로 다른 채용의 서류는 늘 false다.
     */
    private Boolean schoolMentioned;

    public boolean mentionsSchool() {
        return schoolMentioned != null ? schoolMentioned : !BlindMask.attendedSentences(readingText()).isEmpty();
    }

    public void checkSchoolMention() {
        schoolMentioned = !BlindMask.attendedSentences(readingText()).isEmpty();
    }

    /** AI가 읽는 본문. 정제를 마쳤으면 정제 문서를 펼친 글이고, 정제 전이거나 정제에 실패했으면 PDF에서 추출한 본문이다. */
    public String readingText() {
        return normalizationStatus == DocumentNormalizationStatus.COMPLETED && normalizedDocument != null
                ? normalizedDocument.readingText() : text;
    }

    /** 정제가 끝나지 않은 서류인가 (완료도 실패도 아니다). 자격증은 정제하지 않는다. */
    public boolean normalizing() {
        return type != DocumentType.CERTIFICATE && normalizationStatus == DocumentNormalizationStatus.PENDING;
    }

    /** 원본 PDF가 있는데 AI가 읽을 글이 없는 서류인가. 자격증은 본문을 읽지 않는다. */
    public boolean unread() {
        return type != DocumentType.CERTIFICATE && fileId != null && readingText().isBlank();
    }

    /** 원본을 다시 읽는 작업을 맡겼다. 글을 채울 때까지 정제 대기로 두어 분석이 빈 글로 먼저 시작하지 않게 한다. */
    public void awaitRereading(UUID jobId) {
        normalizationStatus = DocumentNormalizationStatus.PENDING;
        queueNormalization(jobId);
    }

    /** 원본을 다시 읽어 얻은 본문. 블라인드 채용이면 가린 글을 받는다. */
    public void fillText(String text) {
        this.text = text;
        checkSchoolMention();
    }

    public void queueNormalization(UUID jobId) {
        normalizationJobId = jobId;
        normalizationUpdatedAt = Instant.now();
    }

    public void completeNormalization(UUID jobId, NormalizedDocument result) {
        if (!awaitsNormalization(jobId)) {
            return;
        }
        if (result == null || !id.equals(result.document().id())
                || !type.name().equalsIgnoreCase(result.document().type())) {
            failNormalization(jobId);
            return;
        }
        normalizedDocument = result;
        normalizationStatus = DocumentNormalizationStatus.COMPLETED;
        normalizationUpdatedAt = Instant.now();
        indexStatus = DocumentNormalizationStatus.PENDING;
        indexJobId = null;
        indexUpdatedAt = Instant.now();
        checkSchoolMention();
    }

    /**
     * 공통 칸 지원서를 그린 서류. 정제할 PDF 글이 없어 바로 정제를 마친 상태로 두고, 정제 문서가 있으면 색인을 기다린다.
     * document가 null이면 원본 파일만 남긴 서류라 AI가 읽을 글이 없다.
     */
    public void completeStructured(NormalizedDocument document) {
        normalizedDocument = document;
        text = document == null ? "" : document.readingText();
        normalizationStatus = DocumentNormalizationStatus.COMPLETED;
        normalizationUpdatedAt = Instant.now();
        indexStatus = document == null ? null : DocumentNormalizationStatus.PENDING;
        indexUpdatedAt = Instant.now();
        checkSchoolMention();
    }

    /**
     * 지원자가 고친 공통 칸 지원서로 서류를 다시 그렸다. 같은 서류의 새 버전이라 ID는 두고 버전을 올려, 색인이 앞 버전을
     * 교체하게 한다. 원본 파일은 새로 올렸을 때만 바뀐다.
     */
    public void reviseStructured(UUID fileId, String fileName, long sizeBytes, NormalizedDocument document) {
        this.fileId = fileId;
        this.fileName = fileName;
        this.sizeBytes = sizeBytes;
        this.revision++;
        this.normalizationJobId = null;
        this.indexJobId = null;
        completeStructured(document);
    }

    public boolean awaitsNormalization(UUID jobId) {
        return normalizationStatus == DocumentNormalizationStatus.PENDING
                && jobId != null && jobId.equals(normalizationJobId);
    }

    public void failNormalization(UUID jobId) {
        if (awaitsNormalization(jobId)) {
            normalizationStatus = DocumentNormalizationStatus.FAILED;
            normalizationUpdatedAt = Instant.now();
        }
    }

    public void failUnqueuedNormalization() {
        if (normalizationStatus == DocumentNormalizationStatus.PENDING) {
            normalizationStatus = DocumentNormalizationStatus.FAILED;
            normalizationUpdatedAt = Instant.now();
        }
    }

    public void queueIndex(UUID jobId) {
        indexJobId = jobId;
        indexUpdatedAt = Instant.now();
    }

    public void finishIndex(UUID jobId, boolean success) {
        if (indexStatus == DocumentNormalizationStatus.PENDING && jobId != null && jobId.equals(indexJobId)) {
            indexStatus = success ? DocumentNormalizationStatus.COMPLETED : DocumentNormalizationStatus.FAILED;
            indexUpdatedAt = Instant.now();
        }
    }

    public ApplicationDocument(UUID applicationId, DocumentType type, UUID fileId, String fileName, long sizeBytes,
            String text) {
        this.id = UUID.randomUUID();
        this.applicationId = applicationId;
        this.type = type;
        this.fileId = fileId;
        this.fileName = fileName;
        this.sizeBytes = sizeBytes;
        this.text = text;
        checkSchoolMention();
    }
}
