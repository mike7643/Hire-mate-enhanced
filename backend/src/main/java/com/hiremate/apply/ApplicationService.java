package com.hiremate.apply;

import com.hiremate.apply.domain.ApplicantSummary;
import com.hiremate.apply.domain.ApplicationDocument;
import com.hiremate.apply.domain.ApplicationDocumentRepository;
import com.hiremate.apply.domain.JobApplication;
import com.hiremate.apply.domain.JobApplicationRepository;
import com.hiremate.file.FileContent;
import com.hiremate.file.FileDownload;
import com.hiremate.file.FileService;
import com.hiremate.file.PdfText;
import com.hiremate.file.StoredFileInfo;
import com.hiremate.global.ApiException;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.ApplicationTarget;
import com.hiremate.posting.ApplicationWindow;
import com.hiremate.posting.BlindMask;
import com.hiremate.posting.DocumentType;
import com.hiremate.posting.PostingService;
import com.hiremate.posting.PublicPostingView;
import com.hiremate.recruit.RecruitService;
import com.hiremate.recruit.StageInfo;
import com.hiremate.recruit.StageStatus;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 지원 접수와 지원서 조회 (FR-06 ~ FR-08). */
@Service
public class ApplicationService {

    private static final Pattern EMAIL = Pattern.compile("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$");
    private static final Pattern PHONE = Pattern.compile("^[0-9+\\-() ]{9,20}$");
    private static final int MAX_SIGN_IN_FAILURES = 5;
    private static final Duration SIGN_IN_LOCK = Duration.ofMinutes(15);

    private final JobApplicationRepository applications;
    private final ApplicationDocumentRepository documents;
    private final PostingService postings;
    private final FileService files;
    private final ApplicationEventPublisher events;
    private final RecruitService recruits;
    private final DemoApplicantPhotos demoPhotos;
    private final ApplicationReadingService readings;
    private final PasswordEncoder passwords;
    /** 이메일이 없어도 비밀번호를 한 번 비교하려고 쓰는 해시. 처음 쓸 때 만든다 */
    private volatile String dummyHash;

    public ApplicationService(JobApplicationRepository applications, ApplicationDocumentRepository documents,
            PostingService postings, FileService files, ApplicationEventPublisher events, RecruitService recruits,
            DemoApplicantPhotos demoPhotos, ApplicationReadingService readings, PasswordEncoder passwords) {
        this.applications = applications;
        this.documents = documents;
        this.postings = postings;
        this.files = files;
        this.events = events;
        this.recruits = recruits;
        this.demoPhotos = demoPhotos;
        this.readings = readings;
        this.passwords = passwords;
    }

    /**
     * 필수 항목이 비면 접수하지 않는다. 같은 채용에 같은 이메일로 두 번 지원할 수 없다 (NFR-06).
     * 지원서 구성이 있는 공고는 공통 칸 지원서를 받아 서류 행으로 그리고, 없는 공고는 PDF 이력서 · 자기소개서를 받는다.
     * 마감한 공고는 마감 전에 시작한 파일 읽기가 마감 뒤에 끝난 지원자에게만 늦은 제출을 받는다 (ApplicationReadingService).
     */
    @Transactional
    public SubmittedApplication submit(UUID postingId, ApplicationForm form) {
        ApplicationTarget target = readings.submitTarget(postingId, form.readingId(), form.resume(),
                form.portfolio(), form.experience());
        String email = form.email() == null ? "" : form.email().trim().toLowerCase(Locale.ROOT);
        String name = form.name() == null ? "" : form.name().trim();
        String phone = form.phone() == null ? "" : form.phone().trim();
        ApplicationContent content = target.form() == null ? null : checkedContent(target, form);
        String certificates = content != null ? content.certificateLines()
                : form.certificates() == null || form.certificates().isBlank() ? null : form.certificates().trim();
        boolean missing = name.isEmpty() || name.length() > 100 || !EMAIL.matcher(email).matches()
                || email.length() > 254 || !PHONE.matcher(phone).matches()
                || !form.consentPrivacy() || !form.consentAi()
                || content == null && missingPdfItems(target, form, certificates)
                || content != null && !validPassword(form.password());
        if (missing) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Fill in the required items.");
        }
        String photoType = form.photo() == null ? null : photoType(form.photo().content());
        if (form.photo() != null && (target.blind() || photoType == null)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PHOTO", "Invalid photo.");
        }
        // 동시에 들어온 접수가 같은 이메일을 둘 다 통과하거나 같은 지원번호를 받지 않게 한다
        applications.lockSubmissions(target.recruitmentId());
        if (applications.existsByRecruitmentIdAndEmail(target.recruitmentId(), email)) {
            throw new ApiException(HttpStatus.CONFLICT, "ALREADY_APPLIED", "This email has already applied.");
        }
        JobApplication application = applications.save(new JobApplication(target.recruitmentId(),
                target.companyId(), postingId, applications.maxApplicationNo(target.recruitmentId()) + 1, name, email,
                phone, certificates));
        if (form.photo() != null) {
            application.setPhotoFileId(files.storePhoto(target.companyId(), photoType,
                    form.photo().content()).fileId());
        }
        if (content != null) {
            application.setPasswordHash(passwords.encode(form.password()));
            application.setContent(content);
            saveStructured(application, DocumentType.RESUME, form.resume(),
                    id -> StructuredDocuments.resume(id, content, target.form()), target.blind());
            saveStructured(application, DocumentType.COVER_LETTER, null,
                    id -> StructuredDocuments.coverLetter(id, content), target.blind());
            saveStructured(application, DocumentType.PORTFOLIO, form.portfolio(),
                    id -> StructuredDocuments.portfolio(id, content), target.blind());
            saveStructured(application, DocumentType.EXPERIENCE, form.experience(),
                    id -> StructuredDocuments.experience(id, content), target.blind());
        } else {
            saveDocument(application, DocumentType.RESUME, form.resume(), target.blind());
            saveDocument(application, DocumentType.COVER_LETTER, form.coverLetter(), target.blind());
            if (form.portfolio() != null) {
                saveDocument(application, DocumentType.PORTFOLIO, form.portfolio(), target.blind());
            }
        }
        readings.finish(postingId, form.readingId());
        events.publishEvent(new ApplicationSubmitted(application.getId(), target.recruitmentId(), target.companyId()));
        return new SubmittedApplication(application.getApplicationNo(), name, target.companyName(),
                target.postingTitle());
    }

    /**
     * 지원자가 이메일과 비밀번호로 이 공고에 낸 지원서를 다시 연다. 이메일이 없거나, 비밀번호가 없는 PDF 지원서거나, 비밀번호가
     * 틀렸거나, 연달아 틀려 잠겨 있으면 모두 같은 401을 돌려 이메일로 지원했는지 드러내지 않는다. 이메일이 없어도 같은 시간이
     * 걸리게 해시를 한 번 비교한다. 틀린 횟수는 실패해도 남긴다.
     */
    @Transactional(noRollbackFor = ApiException.class)
    public UUID signIn(UUID postingId, String email, String password) {
        postings.applicationWindow(postingId);
        String normalized = email == null ? "" : email.trim().toLowerCase(Locale.ROOT);
        JobApplication application = normalized.isEmpty() ? null
                : applications.findByPostingIdAndEmail(postingId, normalized).orElse(null);
        Instant now = Instant.now();
        String hash = application == null || application.getPasswordHash() == null ? dummyHash()
                : application.getPasswordHash();
        boolean matches = password != null && password.length() <= 64 && passwords.matches(password, hash);
        if (application == null || application.getPasswordHash() == null || application.lookupLocked(now)) {
            throw signInFailed();
        }
        if (!matches) {
            application.recordLookupFailure(now, MAX_SIGN_IN_FAILURES, SIGN_IN_LOCK);
            throw signInFailed();
        }
        application.clearLookupFailures();
        return application.getId();
    }

    /** 지원자 본인이 다시 연 지원서. 지원서는 다시 열 때 확인한 그 공고의 것이어야 한다. */
    @Transactional(readOnly = true)
    public MyApplication mine(UUID postingId, UUID applicationId) {
        JobApplication application = own(postingId, applicationId);
        ApplicationWindow window = postings.applicationWindow(postingId);
        MyApplication.Lock lock = lock(application, window);
        List<MyApplication.SubmittedFile> files = documents.findByApplicationId(applicationId).stream()
                .filter(document -> document.getFileId() != null)
                .sorted(Comparator.comparing(ApplicationDocument::getType))
                .map(document -> new MyApplication.SubmittedFile(document.getType(), document.getFileName()))
                .toList();
        return new MyApplication(application.getApplicationNo(), application.getName(), application.getEmail(),
                application.getPhone(), application.getSubmittedAt(), application.getRevisedAt(),
                application.getContent(), files, window.closeAt(), lock == null, lock);
    }

    /**
     * 지원자가 마감 전에 공통 칸 지원서를 고친다. 접수 때와 같이 공고 구성에 맞는지 보고, 서류 행을 같은 ID로 다시 그린 뒤 색인과
     * 분석을 다시 맡긴다. 마감했거나 첫 전형이 시작된 지원서는 409다. 합격 · 불합격 같은 전형 결과는 건드리지 않는다.
     */
    @Transactional
    public MyApplication revise(UUID postingId, UUID applicationId, ApplicationRevision revision) {
        JobApplication application = own(postingId, applicationId);
        ApplicationWindow window = postings.applicationWindow(postingId);
        ApplicationTarget target = window.target();
        if (lock(application, window) != null || target.form() == null) {
            throw new ApiException(HttpStatus.CONFLICT, "APPLICATION_LOCKED", "The application can no longer change.");
        }
        Map<DocumentType, ApplicationDocument> existing = documents.findByApplicationId(applicationId).stream()
                .collect(Collectors.toMap(ApplicationDocument::getType, Function.identity()));
        int resumePages = originalPages(application, existing.get(DocumentType.RESUME), revision.resume());
        int portfolioPages = originalPages(application, existing.get(DocumentType.PORTFOLIO), revision.portfolio());
        int experiencePages = originalPages(application, existing.get(DocumentType.EXPERIENCE), revision.experience());
        ApplicationFormSpec.FilePolicy policy = target.form().files();
        boolean uploaded = revision.resume() != null || revision.portfolio() != null || revision.experience() != null;
        if (revision.content() == null || policy == ApplicationFormSpec.FilePolicy.NONE && uploaded
                || policy == ApplicationFormSpec.FilePolicy.REQUIRED && resumePages == 0 && portfolioPages == 0) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Fill in the required items.");
        }
        ApplicationContent content = revision.content().checked(target.form(), resumePages, portfolioPages,
                experiencePages);
        application.revise(content, content.certificateLines());
        reviseStructured(application, DocumentType.RESUME, existing.get(DocumentType.RESUME), revision.resume(),
                id -> StructuredDocuments.resume(id, content, target.form()), target.blind());
        reviseStructured(application, DocumentType.COVER_LETTER, existing.get(DocumentType.COVER_LETTER), null,
                id -> StructuredDocuments.coverLetter(id, content), target.blind());
        reviseStructured(application, DocumentType.PORTFOLIO, existing.get(DocumentType.PORTFOLIO),
                revision.portfolio(), id -> StructuredDocuments.portfolio(id, content), target.blind());
        reviseStructured(application, DocumentType.EXPERIENCE, existing.get(DocumentType.EXPERIENCE),
                revision.experience(), id -> StructuredDocuments.experience(id, content), target.blind());
        readings.finish(postingId, revision.readingId());
        events.publishEvent(new ApplicationRevised(applicationId, target.recruitmentId(), target.companyId()));
        return mine(postingId, applicationId);
    }

    /** 고칠 수 없는 이유. 공고가 접수 중이고 첫 전형이 시작 전이어야 고칠 수 있다. */
    private MyApplication.Lock lock(JobApplication application, ApplicationWindow window) {
        if (window.state() != PublicPostingView.State.OPEN) {
            return MyApplication.Lock.CLOSED;
        }
        boolean started = recruits.get(application.getCompanyId(), application.getRecruitmentId()).stages().stream()
                .anyMatch(stage -> stage.status() != StageStatus.PENDING);
        return started ? MyApplication.Lock.IN_PROGRESS : null;
    }

    /** 다시 연 지원서. 다른 공고의 지원서나 PDF 지원서는 404다. */
    private JobApplication own(UUID postingId, UUID applicationId) {
        return applications.findById(applicationId)
                .filter(application -> application.getPostingId().equals(postingId)
                        && application.getContent() != null)
                .orElseThrow(ApplicationService::notFound);
    }

    /** 고친 지원서가 가리킬 수 있는 원본의 쪽 수. 새로 올렸으면 그 파일, 아니면 먼저 올린 원본이다. 없으면 0이다. */
    private int originalPages(JobApplication application, ApplicationDocument document,
            ApplicationForm.Upload upload) {
        if (upload != null) {
            return pages(upload);
        }
        return document == null || document.getFileId() == null ? 0
                : PdfText.pageCount(files.read(application.getCompanyId(), document.getFileId()).bytes());
    }

    /**
     * 고친 칸으로 서류 행을 다시 그린다. 있던 행은 ID를 두고 버전을 올리고, 없던 행은 새로 만든다. 그릴 칸도 원본도 없으면 행을
     * 지운다.
     */
    private void reviseStructured(JobApplication application, DocumentType type, ApplicationDocument document,
            ApplicationForm.Upload upload, Function<UUID, Optional<NormalizedDocument>> render, boolean blind) {
        if (document == null) {
            saveStructured(application, type, upload, render, blind);
            return;
        }
        StoredFileInfo stored = upload == null ? null
                : files.storePdf(application.getCompanyId(), upload.fileName(), upload.content());
        UUID replaced = document.getFileId();
        UUID fileId = stored == null ? replaced : stored.fileId();
        Optional<NormalizedDocument> rendered = render.apply(document.getId())
                .map(drawn -> blind ? drawn.forSearch("", true) : drawn);
        if (rendered.isEmpty() && fileId == null) {
            documents.delete(document);
            return;
        }
        document.reviseStructured(fileId,
                stored == null ? fileId == null ? type.label() : document.getFileName() : stored.originalName(),
                stored == null ? fileId == null ? 0 : document.getSizeBytes() : stored.size(),
                rendered.orElse(null));
        if (stored != null) {
            // 원본을 새로 올렸으면 앞 버전의 원본은 더 쓰지 않는다
            files.delete(application.getCompanyId(), replaced);
        }
    }

    private String dummyHash() {
        if (dummyHash == null) {
            dummyHash = passwords.encode(UUID.randomUUID().toString());
        }
        return dummyHash;
    }

    private static ApiException signInFailed() {
        return new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_CREDENTIALS",
                "The email or password is incorrect.");
    }

    /** 지원서를 조회하고 고칠 때 쓸 비밀번호. 8~64자이고 공백만은 안 된다. */
    private static boolean validPassword(String password) {
        return password != null && password.length() >= 8 && password.length() <= 64 && !password.isBlank();
    }

    /**
     * 공통 칸 지원서가 공고 구성에 맞는지 본 결과. 파일은 구성의 정책(받지 않음 · 선택 · 이력서나 포트폴리오 하나 이상)을 따르고,
     * 경험기술서는 늘 선택이다. 자기소개서는 회사 문항 답이라 PDF를 받지 않는다.
     */
    private static ApplicationContent checkedContent(ApplicationTarget target, ApplicationForm form) {
        ApplicationFormSpec.FilePolicy files = target.form().files();
        boolean hasFile = form.resume() != null || form.portfolio() != null;
        if (form.content() == null || form.coverLetter() != null
                || files == ApplicationFormSpec.FilePolicy.NONE && (hasFile || form.experience() != null)
                || files == ApplicationFormSpec.FilePolicy.REQUIRED && !hasFile) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Fill in the required items.");
        }
        return form.content().checked(target.form(), pages(form.resume()), pages(form.portfolio()),
                pages(form.experience()));
    }

    private static int pages(ApplicationForm.Upload upload) {
        return upload == null ? 0 : PdfText.pageCount(upload.content());
    }

    /** 구성이 없는 공고의 PDF 지원서에서 빠진 필수 항목이 있는가. 공통 칸 지원서는 받지 않는다. */
    private static boolean missingPdfItems(ApplicationTarget target, ApplicationForm form, String certificates) {
        return form.content() != null || form.experience() != null || form.resume() == null
                || form.coverLetter() == null
                || target.requiredExtras().contains(DocumentType.PORTFOLIO) && form.portfolio() == null
                || target.requiredExtras().contains(DocumentType.CERTIFICATE) && certificates == null
                || certificates != null && certificates.length() > 1000;
    }

    /** 블라인드 채용이면 제출 전에 서류에서 찾은 학교 이름을 알려 준다. 제출을 막지는 않는다. 파일이 없으면 null이다. */
    @Transactional(readOnly = true)
    public SchoolCheck checkSchools(UUID postingId, ApplicationForm.Upload resume, ApplicationForm.Upload coverLetter,
            ApplicationForm.Upload portfolio, ApplicationForm.Upload experience) {
        if (!postings.openTarget(postingId).blind()) {
            return new SchoolCheck(List.of());
        }
        List<SchoolCheck.Found> found = new ArrayList<>();
        Map<DocumentType, ApplicationForm.Upload> uploads = new LinkedHashMap<>();
        uploads.put(DocumentType.RESUME, resume);
        uploads.put(DocumentType.COVER_LETTER, coverLetter);
        uploads.put(DocumentType.PORTFOLIO, portfolio);
        uploads.put(DocumentType.EXPERIENCE, experience);
        uploads.forEach((type, upload) -> {
            List<String> names = upload == null ? List.of() : BlindMask.schoolNames(PdfText.extract(upload.content()));
            if (!names.isEmpty()) {
                found.add(new SchoolCheck.Found(type, names));
            }
        });
        return new SchoolCheck(found);
    }

    /** 접수 현황. 최근에 지원한 순서다. */
    @Transactional(readOnly = true)
    public ApplicationPage page(UUID companyId, UUID recruitmentId, int page, int size) {
        Page<JobApplication> found = applications.findByRecruitmentIdAndCompanyIdOrderBySubmittedAtDesc(
                recruitmentId, companyId, PageRequest.of(Math.max(page, 0), Math.clamp(size, 1, 100)));
        Map<UUID, List<DocumentType>> types = documents
                .findByApplicationIdIn(found.stream().map(JobApplication::getId).toList()).stream()
                .collect(Collectors.groupingBy(ApplicationDocument::getApplicationId,
                        Collectors.mapping(ApplicationDocument::getType, Collectors.toList())));
        boolean hidden = hidesIdentity(companyId, recruitmentId);
        return new ApplicationPage(found.getTotalElements(), found.stream()
                .map(application -> {
                    List<DocumentType> submitted = new ArrayList<>(types.getOrDefault(application.getId(), List.of()));
                    if (application.getCertificates() != null) {
                        submitted.add(DocumentType.CERTIFICATE);
                    }
                    submitted.sort(Comparator.naturalOrder());
                    return new ApplicationSummary(application.getId(), application.getApplicationNo(),
                            hidden ? ApplicantInfo.blindName(application.getApplicationNo()) : application.getName(),
                            application.getSubmittedAt(), submitted);
                })
                .toList());
    }

    @Transactional(readOnly = true)
    public long count(UUID companyId, UUID recruitmentId) {
        return applications.countByRecruitmentIdAndCompanyId(recruitmentId, companyId);
    }

    @Transactional(readOnly = true)
    public List<ApplicantInfo> applicants(UUID companyId, UUID recruitmentId) {
        boolean hidden = hidesIdentity(companyId, recruitmentId);
        List<ApplicantSummary> summaries = applications.findSummaries(recruitmentId, companyId);
        Set<UUID> unreadable = applications.findUnreadable(summaries.stream().map(ApplicantSummary::id).toList());
        return summaries.stream()
                .map(summary -> toInfo(summary, hidden, unreadable.contains(summary.id())))
                .toList();
    }

    @Transactional(readOnly = true)
    public List<ApplicantInfo> applicants(UUID companyId, List<UUID> applicationIds) {
        Identity identity = new Identity(companyId);
        Set<UUID> unreadable = applications.findUnreadable(applicationIds);
        return applications.findByIdInAndCompanyId(applicationIds, companyId).stream()
                .map(application -> identity.info(application, unreadable.contains(application.getId())))
                .toList();
    }

    /**
     * 서류에 출신 학교를 다닌 문맥으로 쓴 지원서. 블라인드 채용 서류 전형이 위반 의심 지원자를 모을 때 쓴다.
     * 서류를 저장할 때 표시해 둔 값을 읽고 본문은 읽지 않는다.
     */
    @Transactional(readOnly = true)
    public Set<UUID> schoolMentioners(UUID companyId, UUID recruitmentId) {
        Set<UUID> found = new HashSet<>(documents.findSchoolMentioners(recruitmentId, companyId));
        // 표시가 생기기 전에 저장한 서류는 표시를 채울 때까지 본문으로 확인한다
        documents.findSchoolUnchecked(recruitmentId, companyId).stream()
                .filter(ApplicationDocument::mentionsSchool)
                .map(ApplicationDocument::getApplicationId)
                .forEach(found::add);
        return found;
    }

    /** 출신 학교 표시가 없는 예전 서류를 한 묶음 채우고 채운 개수를 돌려준다. */
    @Transactional
    public int fillSchoolMentions() {
        List<ApplicationDocument> unchecked = documents.findSchoolUnchecked(PageRequest.of(0, 200));
        unchecked.forEach(ApplicationDocument::checkSchoolMention);
        return unchecked.size();
    }

    /**
     * 지원자의 실제 이름과 이메일. 블라인드 채용에서도 가리지 않으므로 메일 발송과 외부 평가 결과 매칭에만 쓰고, 화면이나 AI로
     * 넘기지 않는다.
     */
    @Transactional(readOnly = true)
    public List<ApplicantContact> contacts(UUID companyId, Collection<UUID> applicationIds) {
        return applications.findByIdInAndCompanyId(List.copyOf(applicationIds), companyId).stream()
                .map(application -> new ApplicantContact(application.getId(), application.getApplicationNo(),
                        application.getName(), application.getEmail()))
                .toList();
    }

    /** 블라인드 채용 공고인지. 안내 메일에 지원자 본인의 지원번호를 알려 줄 때 쓴다. */
    @Transactional(readOnly = true)
    public boolean blind(UUID companyId, UUID recruitmentId) {
        return postings.view(companyId, recruitmentId).content().blind();
    }

    /** 채용 지원자 전원의 제출 문서. AI Chat이 후보의 근거를 찾을 때 쓴다. */
    @Transactional(readOnly = true)
    public Map<UUID, List<ApplicantDocument>> documents(UUID companyId, UUID recruitmentId) {
        Map<UUID, JobApplication> byId = applications.findByRecruitmentIdAndCompanyId(recruitmentId, companyId)
                .stream()
                .collect(Collectors.toMap(JobApplication::getId, Function.identity()));
        Identity identity = new Identity(companyId);
        return documents.findByApplicationIdIn(List.copyOf(byId.keySet())).stream()
                .filter(document -> readable(byId.get(document.getApplicationId()), document))
                .sorted(Comparator.comparing(ApplicationDocument::getType))
                .collect(Collectors.groupingBy(ApplicationDocument::getApplicationId,
                        Collectors.mapping(document -> identity.document(byId.get(document.getApplicationId()),
                                document), Collectors.toList())));
    }

    /** 제출 문서 본문에 낱말이 들어 있는 지원서. */
    @Transactional(readOnly = true)
    public List<UUID> searchDocuments(UUID companyId, UUID recruitmentId, String keyword) {
        List<UUID> found = documents.searchText(recruitmentId, companyId, keyword);
        if (found.isEmpty() || !hidesIdentity(companyId, recruitmentId)) {
            return found;
        }
        // 저장한 본문은 가리기 전 글이라, 실제 이름으로 찾으면 그 지원자를 결과에서 뺀다
        Set<UUID> revealing = applications.findByIdInAndCompanyId(found, companyId).stream()
                .filter(application -> !BlindMask.maskApplicant(keyword, application.getName())
                        .equals(BlindMask.maskApplicant(keyword, "")))
                .map(JobApplication::getId)
                .collect(Collectors.toSet());
        return found.stream().filter(id -> !revealing.contains(id)).toList();
    }

    @Transactional(readOnly = true)
    public ApplicantDetail detail(UUID companyId, UUID applicationId) {
        JobApplication application = application(companyId, applicationId);
        Identity identity = new Identity(companyId);
        return new ApplicantDetail(
                identity.info(application, !applications.findUnreadable(List.of(applicationId)).isEmpty()),
                application.getPhone(), application.getCertificates(),
                documents.findByApplicationId(applicationId).stream()
                        .sorted(Comparator.comparing(ApplicationDocument::getType))
                        .map(document -> identity.document(application, document))
                        .toList(),
                application.getContent() == null ? null
                        : identity.content(application, blind(companyId, application.getRecruitmentId())));
    }

    /** 분석 Agent가 정리한 결과. 회사 범위 검증은 이벤트를 발행한 접수 단계에서 끝났다. */
    @Transactional
    public void recordAnalysis(UUID applicationId, ApplicationAnalysis analysis) {
        applications.findById(applicationId).ifPresent(application -> application.recordAnalysis(analysis));
    }

    /** 지원서의 기업 ID. 이벤트로 받은 지원서라 기업 범위 확인 없이 읽는다. */
    @Transactional(readOnly = true)
    public UUID companyOf(UUID applicationId) {
        return applications.findById(applicationId).orElseThrow(ApplicationService::notFound).getCompanyId();
    }

    /** 상 · 중으로 판정한 인재상을 남긴다. 상은 전체 지원자 정렬에, 상 · 중은 전체 지원자 거르기에 쓴다. */
    @Transactional
    public void recordTalents(UUID applicationId, List<String> high, List<String> mid) {
        applications.findById(applicationId).ifPresent(application -> application.recordTalents(high, mid));
    }

    @Transactional
    public void markAnalysisFailed(UUID applicationId) {
        applications.findById(applicationId).ifPresent(JobApplication::markAnalysisFailed);
    }

    /** 분석에 실패한 지원서를 다시 분석한다 (NFR-05). 분석 중이거나 끝난 지원서는 409다. */
    @Transactional
    public void retryAnalysis(UUID companyId, UUID recruitmentId, UUID applicationId) {
        JobApplication application = application(companyId, applicationId);
        if (!application.getRecruitmentId().equals(recruitmentId)) {
            throw notFound();
        }
        if (application.getAnalysisStatus() != AnalysisStatus.FAILED) {
            throw new ApiException(HttpStatus.CONFLICT, "ANALYSIS_NOT_FAILED",
                    "Only a failed analysis can be retried.");
        }
        application.requestAnalysis();
        events.publishEvent(new ApplicationAnalysisRequested(applicationId, recruitmentId, companyId));
    }

    /** submittedBefore 전에 접수했는데 아직 분석 중인 지원서. 분석 작업을 잃었을 때 다시 맡기는 데 쓴다. */
    @Transactional(readOnly = true)
    public List<ApplicationAnalysisRequested> pendingAnalyses(Instant submittedBefore) {
        return applications.findByAnalysisStatusAndSubmittedAtBefore(AnalysisStatus.PENDING, submittedBefore).stream()
                .map(application -> new ApplicationAnalysisRequested(application.getId(),
                        application.getRecruitmentId(), application.getCompanyId()))
                .toList();
    }

    /**
     * 원본 PDF에 지원자 이름이 그대로 있는 서류. 블라인드 채용에서 마지막 전형 결과를 확정하기 전에만 알린다. 화면은 이름을
     * 가려 보여 주므로, 원본을 열면 이름이 보인다고 안내만 한다. 원본에 남은 출신 학교 · 학점은 HR이 블라인드 위반을
     * 확인하려고 여는 것이라 알리지 않는다. 공통 칸 지원서에 붙인 원본은 글을 읽어 두지 않아 이름이 있다고 본다.
     */
    @Transactional(readOnly = true)
    public List<DocumentType> originalsWithName(UUID companyId, UUID applicationId) {
        JobApplication application = application(companyId, applicationId);
        if (!new Identity(companyId).hides(application)) {
            return List.of();
        }
        boolean structured = application.getContent() != null;
        return documents.findByApplicationId(applicationId).stream()
                .filter(document -> structured ? document.getFileId() != null
                        : !BlindMask.maskApplicant(document.getText(), application.getName())
                                .equals(document.getText()))
                .map(ApplicationDocument::getType)
                .sorted()
                .toList();
    }

    /** 정제를 마친 서류의 정제 문서. 블라인드 채용이면 본문과 같이 지원자 이름을 가린다 (저장된 JSON은 바꾸지 않는다). */
    @Transactional(readOnly = true)
    public List<NormalizedDocumentView> normalizedDocuments(UUID companyId, UUID applicationId) {
        JobApplication application = application(companyId, applicationId);
        boolean hidden = new Identity(companyId).hides(application);
        return documents.findByApplicationId(applicationId).stream()
                .filter(document -> document.getNormalizationStatus() == DocumentNormalizationStatus.COMPLETED
                        && document.getNormalizedDocument() != null)
                .sorted(Comparator.comparing(ApplicationDocument::getType))
                .map(document -> new NormalizedDocumentView(document.getType(), hidden
                        ? document.getNormalizedDocument().forSearch(application.getName(), false)
                        : document.getNormalizedDocument()))
                .toList();
    }

    /** 분석에 넘길 제출 자료. 이벤트로 받은 지원서라 기업 범위 확인 없이 읽는다. */
    @Transactional(readOnly = true)
    public ApplicantDetail detailForAnalysis(UUID applicationId) {
        JobApplication application = applications.findById(applicationId).orElseThrow();
        ApplicantDetail detail = detail(application.getCompanyId(), applicationId);
        if (application.getContent() == null) {
            return detail;
        }
        return new ApplicantDetail(detail.info(), detail.phone(), detail.certificates(),
                detail.documents().stream().filter(document -> !document.text().isBlank()).toList(),
                detail.content());
    }

    /**
     * AI에 줄 서류인가. 공통 칸 지원서에서 원본 파일만 남은 서류는 칸이 비어 읽을 글이 없어 뺀다.
     * PDF 지원서는 지금처럼 모두 준다.
     */
    private static boolean readable(JobApplication application, ApplicationDocument document) {
        return application.getContent() == null || !document.readingText().isBlank();
    }

    @Transactional(readOnly = true)
    public FileDownload documentContent(UUID companyId, UUID recruitmentId, UUID applicationId, DocumentType type) {
        JobApplication application = application(companyId, applicationId);
        if (!application.getRecruitmentId().equals(recruitmentId)) {
            throw notFound();
        }
        ApplicationDocument document = documents.findByApplicationId(applicationId).stream()
                .filter(candidate -> candidate.getType() == type)
                .findFirst()
                .orElseThrow(ApplicationService::notFound);
        if (document.getFileId() == null) {
            // 공통 칸 지원서의 서류는 원본 PDF 없이 칸만 있을 수 있다
            throw new ApiException(HttpStatus.NOT_FOUND, "DOCUMENT_NOT_FOUND", "The document has no original file.");
        }
        // 원본 PDF는 열 수 있지만, 내려받는 파일 이름에 지원자 이름이 들어 있을 수 있어 블라인드 채용이면 바꾼다
        return files.download(companyId, document.getFileId(),
                new Identity(companyId).hides(application) ? blindFileName(application, type) : null);
    }

    @Transactional(readOnly = true)
    public ApplicationPhoto photoContent(UUID companyId, UUID recruitmentId, UUID applicationId) {
        JobApplication application = application(companyId, applicationId);
        if (!application.getRecruitmentId().equals(recruitmentId) || new Identity(companyId).hides(application)) {
            throw notFound();
        }
        if (application.getPhotoFileId() == null) {
            if (!demoPhotos.enabled(recruitmentId)) {
                throw notFound();
            }
            return new ApplicationPhoto(files.exampleApplicantPhoto(DemoApplicantPhotos.index(applicationId,
                    application.getName())), "image/png", true);
        }
        FileContent content = files.read(companyId, application.getPhotoFileId());
        return new ApplicationPhoto(content.bytes(), content.info().contentType(), false);
    }

    private static String photoType(byte[] bytes) {
        if (bytes.length > 5 * 1024 * 1024) {
            return null;
        }
        if (startsWith(bytes, new byte[] {(byte) 0xff, (byte) 0xd8, (byte) 0xff})) {
            return "image/jpeg";
        }
        if (startsWith(bytes, new byte[] {(byte) 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a})) {
            return "image/png";
        }
        if (bytes.length >= 12 && startsWith(bytes, new byte[] {0x52, 0x49, 0x46, 0x46})
                && bytes[8] == 0x57 && bytes[9] == 0x45 && bytes[10] == 0x42 && bytes[11] == 0x50) {
            return "image/webp";
        }
        return null;
    }

    private static boolean startsWith(byte[] bytes, byte[] signature) {
        return bytes.length >= signature.length && java.util.Arrays.equals(bytes, 0, signature.length,
                signature, 0, signature.length);
    }

    /** 블라인드 채용이면 본문의 학교 이름과 학점을 가려 저장한다. AI는 이 본문만 읽는다. 원본 PDF는 그대로 둔다. */
    private void saveDocument(JobApplication application, DocumentType type, ApplicationForm.Upload upload,
            boolean blind) {
        StoredFileInfo stored = files.storePdf(application.getCompanyId(), upload.fileName(), upload.content());
        String text = PdfText.extract(upload.content());
        documents.save(new ApplicationDocument(application.getId(), type, stored.fileId(), stored.originalName(),
                stored.size(), blind ? BlindMask.mask(text) : text));
    }

    /**
     * 공통 칸 지원서를 그린 서류 행. 원본 PDF를 올렸으면 그 서류의 원본으로 붙인다. 본문은 원본 PDF의 글이 아니라 지원서 칸이다.
     * 블라인드 채용이면 PDF 서류와 같이 학교 이름과 학점을 가려 저장한다. 그릴 칸도 원본도 없으면 행을 만들지 않는다.
     */
    private void saveStructured(JobApplication application, DocumentType type, ApplicationForm.Upload original,
            Function<UUID, Optional<NormalizedDocument>> render, boolean blind) {
        StoredFileInfo stored = original == null ? null
                : files.storePdf(application.getCompanyId(), original.fileName(), original.content());
        ApplicationDocument document = new ApplicationDocument(application.getId(), type,
                stored == null ? null : stored.fileId(), stored == null ? type.label() : stored.originalName(),
                stored == null ? 0 : stored.size(), "");
        Optional<NormalizedDocument> rendered = render.apply(document.getId())
                .map(drawn -> blind ? drawn.forSearch("", true) : drawn);
        if (rendered.isEmpty() && stored == null) {
            return;
        }
        document.completeStructured(rendered.orElse(null));
        documents.save(document);
    }

    private JobApplication application(UUID companyId, UUID applicationId) {
        return applications.findByIdAndCompanyId(applicationId, companyId).orElseThrow(ApplicationService::notFound);
    }

    private static ApiException notFound() {
        return new ApiException(HttpStatus.NOT_FOUND, "APPLICATION_NOT_FOUND", "Application not found.");
    }

    /**
     * 블라인드 채용에서 마지막 전형 결과를 확정하기 전이면 HR · 면접관 화면과 AI에 지원자 이름을 주지 않는다. 이름은
     * 지원번호로 부르고, 서류 본문과 파일 이름의 이름도 가린다. 이메일과 연락처는 지원자에게 따로 안내할 때 필요해 그대로 준다.
     * 결과를 확정하면 최종 합격자 처리를 위해 이름도 보인다.
     */
    private boolean hidesIdentity(UUID companyId, UUID recruitmentId) {
        if (!blind(companyId, recruitmentId)) {
            return false;
        }
        return recruits.get(companyId, recruitmentId).stages().stream()
                .max(Comparator.comparingInt(StageInfo::seq))
                .map(last -> last.status() != StageStatus.CONFIRMED && last.status() != StageStatus.DONE)
                .orElse(true);
    }

    /** 요청 하나 동안 채용별로 가릴지 한 번만 확인한다. */
    private final class Identity {

        private final UUID companyId;
        private final Map<UUID, Boolean> hidden = new HashMap<>();

        Identity(UUID companyId) {
            this.companyId = companyId;
        }

        boolean hides(JobApplication application) {
            return hidden.computeIfAbsent(application.getRecruitmentId(),
                    recruitmentId -> hidesIdentity(companyId, recruitmentId));
        }

        ApplicantInfo info(JobApplication application, boolean unreadable) {
            return toInfo(application, hides(application), unreadable);
        }

        /** 제출한 카드. 블라인드 채용이면 저장한 서류처럼 학교 이름과 학점을, 이름을 가릴 때면 이름도 가린다. */
        ApplicationContent content(JobApplication application, boolean blind) {
            String name = hides(application) ? application.getName() : "";
            return application.getContent()
                    .masked(value -> BlindMask.maskApplicant(blind ? BlindMask.mask(value) : value, name));
        }

        ApplicantDocument document(JobApplication application, ApplicationDocument document) {
            String text = hides(application) ? BlindMask.maskApplicant(document.readingText(), application.getName())
                    : document.readingText();
            String fileName = hides(application) ? blindFileName(application, document.getType())
                    : document.getFileName();
            return new ApplicantDocument(document.getType(), document.getFileId(), fileName, document.getSizeBytes(),
                    text);
        }
    }

    /** 블라인드 채용에서 보이는 서류 파일 이름. 지원자가 올린 파일 이름에는 이름이 들어 있곤 하다 (예: 김가온_이력서.pdf). */
    private static String blindFileName(JobApplication application, DocumentType type) {
        return ApplicantInfo.blindName(application.getApplicationNo()) + "_" + type.label() + ".pdf";
    }

    private static ApplicantInfo toInfo(ApplicantSummary summary, boolean hidden, boolean unreadable) {
        return new ApplicantInfo(summary.id(), summary.recruitmentId(), summary.applicationNo(),
                hidden ? ApplicantInfo.blindName(summary.applicationNo()) : summary.name(), summary.email(),
                summary.careerYears(), summary.lastCompany(), JobApplication.lines(summary.qualificationShortfalls()),
                summary.analysisStatus(), summary.submittedAt(), JobApplication.marks(summary.criterionMarks()),
                JobApplication.lines(summary.highTalents()), JobApplication.lines(summary.midTalents()), unreadable);
    }

    private static ApplicantInfo toInfo(JobApplication application, boolean hidden, boolean unreadable) {
        return new ApplicantInfo(application.getId(), application.getRecruitmentId(), application.getApplicationNo(),
                hidden ? ApplicantInfo.blindName(application.getApplicationNo()) : application.getName(),
                application.getEmail(), application.getCareerYears(),
                application.getLastCompany(), application.shortfalls(), application.getAnalysisStatus(),
                application.getSubmittedAt(), application.criterionMarks(), application.highTalents(),
                application.midTalents(), unreadable);
    }
}
