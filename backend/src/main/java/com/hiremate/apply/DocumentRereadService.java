package com.hiremate.apply;

import com.hiremate.apply.domain.ApplicationDocument;
import com.hiremate.apply.domain.ApplicationDocumentRepository;
import com.hiremate.apply.domain.JobApplication;
import com.hiremate.apply.domain.JobApplicationRepository;
import com.hiremate.file.FileService;
import com.hiremate.file.PdfText;
import com.hiremate.global.ApiException;
import com.hiremate.job.JobQueue;
import com.hiremate.posting.BlindMask;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 서류의 글자를 읽지 못한 지원자(ApplicantInfo.unreadable)의 원본을 다시 읽는다. 담당자가 누르면 글자가 없는 서류의 원본을 AI
 * 워커에 맡기고, 읽은 글로 본문을 채운 뒤 접수 때처럼 정제와 분석을 잇는다. 그동안은 분석 중이다. 읽지 못했으면 끝난 분석으로
 * 돌아가 다시 못 읽은 지원자가 되고, 담당자가 다시 누를 수 있다.
 */
@Service
public class DocumentRereadService {

    public static final String JOB = "application/transcribe";

    private final JobApplicationRepository applications;
    private final ApplicationDocumentRepository documents;
    private final FileService files;
    private final JobQueue jobs;
    private final ApplicationService applicationService;
    private final DocumentNormalizationService normalization;

    public DocumentRereadService(JobApplicationRepository applications, ApplicationDocumentRepository documents,
            FileService files, JobQueue jobs, ApplicationService applicationService,
            DocumentNormalizationService normalization) {
        this.applications = applications;
        this.documents = documents;
        this.files = files;
        this.jobs = jobs;
        this.applicationService = applicationService;
        this.normalization = normalization;
    }

    /**
     * 못 읽은 서류를 다시 읽게 맡긴다. 못 읽은 지원자가 아니거나 이미 다시 읽는 중이면 409다. 지원서를 잠가 동시에 두 번 눌러도
     * 한 번만 맡긴다. 원본을 열지 못하거나 맡기지 못하면 아무것도 바꾸지 않고 요청이 실패한다.
     */
    @Transactional
    public void request(UUID companyId, UUID recruitmentId, UUID applicationId) {
        JobApplication application = applications.findLockedByIdAndCompanyId(applicationId, companyId)
                .filter(found -> found.getRecruitmentId().equals(recruitmentId))
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "APPLICATION_NOT_FOUND",
                        "Application not found."));
        if (applications.findUnreadable(List.of(applicationId)).isEmpty()) {
            throw new ApiException(HttpStatus.CONFLICT, "DOCUMENTS_READABLE",
                    "Only documents without readable text can be read again.");
        }
        List<ApplicationDocument> unread = documents.findByApplicationId(applicationId).stream()
                .filter(ApplicationDocument::unread).toList();
        UUID jobId = jobs.enqueue(JOB, applicationId.toString(), new DocumentTranscribeRequest(unread.stream()
                .map(document -> {
                    byte[] content = files.read(companyId, document.getFileId()).bytes();
                    return new DocumentTranscribeRequest.Document(document.getId(), document.getType(),
                            PdfText.pageCount(content), content);
                }).toList()));
        unread.forEach(document -> document.awaitRereading(jobId));
        application.requestAnalysis();
    }

    /**
     * 읽은 글로 본문을 채우고 정제를 맡긴다. 블라인드 채용이면 접수 때처럼 가린 글을 저장하고, 정제에도 가린 글만 보낸다. 글자가
     * 하나도 없으면 다시 분석하지 않는다. 다른 작업의 늦은 결과는 버린다.
     */
    @Transactional
    public void complete(UUID applicationId, UUID jobId, DocumentTranscript transcript) {
        JobApplication application = applications.findById(applicationId).orElse(null);
        List<ApplicationDocument> waiting = waiting(applicationId, jobId);
        if (application == null || waiting.isEmpty()) {
            return;
        }
        boolean blind = applicationService.blind(application.getCompanyId(), application.getRecruitmentId());
        Map<UUID, List<PdfText.Page>> read = transcript.documents().stream().collect(Collectors.toMap(
                DocumentTranscript.Document::documentId, document -> document.pages().stream()
                        .map(page -> new PdfText.Page(page.number(),
                                blind ? BlindMask.mask(page.text()) : page.text(), List.of()))
                        .toList()));
        boolean filled = false;
        for (ApplicationDocument document : waiting) {
            List<PdfText.Page> pages = read.getOrDefault(document.getId(), List.of());
            String text = new PdfText.Result(pages.size(), pages, List.of()).text();
            if (!text.isBlank()) {
                document.fillText(text);
                filled = true;
            }
            normalization.enqueue(application, document, pages);
        }
        if (filled) {
            normalization.announceIfNormalized(applicationId);
        } else {
            application.keepAnalysis();
        }
    }

    /** 읽는 작업이 실패했다. 끝난 분석으로 돌아가 못 읽은 지원자로 다시 보인다. */
    @Transactional
    public void fail(UUID applicationId, UUID jobId) {
        List<ApplicationDocument> waiting = waiting(applicationId, jobId);
        if (!waiting.isEmpty()) {
            waiting.forEach(document -> document.failNormalization(jobId));
            applications.findById(applicationId).ifPresent(JobApplication::keepAnalysis);
        }
    }

    private List<ApplicationDocument> waiting(UUID applicationId, UUID jobId) {
        return documents.findIdsByApplicationId(applicationId).stream()
                .flatMap(id -> documents.findLockedById(id).stream())
                .filter(document -> document.awaitsNormalization(jobId))
                .toList();
    }
}
