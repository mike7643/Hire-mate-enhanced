package com.hiremate.apply.api;

import com.hiremate.apply.ApplicationContent;
import com.hiremate.apply.ApplicationForm;
import com.hiremate.apply.ApplicationPage;
import com.hiremate.apply.ApplicationPhoto;
import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.ApplicationRevision;
import com.hiremate.apply.ApplicationService;
import com.hiremate.apply.MyApplication;
import com.hiremate.apply.ReadingStatus;
import com.hiremate.apply.SchoolCheck;
import com.hiremate.apply.SubmittedApplication;
import com.hiremate.file.FileContent;
import com.hiremate.global.ApiException;
import com.hiremate.global.AuthenticatedMember;
import com.hiremate.posting.DocumentType;
import io.swagger.v3.oas.annotations.Parameter;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpSession;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

@RestController
public class ApplyController {

    private final ApplicationService applications;
    private final ApplicationReadingService readings;
    private final JsonMapper json;
    /** 지원서를 다시 열고 고칠 수 있는 시간 */
    private static final Duration APPLICANT_SESSION = Duration.ofMinutes(30);

    public ApplyController(ApplicationService applications, ApplicationReadingService readings, JsonMapper json) {
        this.applications = applications;
        this.readings = readings;
        this.json = json;
    }

    /** 지원서 제출 (APL-02). 로그인 없이 쓰는 공개 API다. */
    @PostMapping(path = "/api/public/postings/{postingId}/applications",
            consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public SubmittedApplication submit(@PathVariable UUID postingId, @RequestParam String name,
            @RequestParam String email, @RequestParam String phone,
            @RequestParam(required = false) String certificates, @RequestParam boolean consentPrivacy,
            @RequestParam boolean consentAi, @RequestPart(required = false) MultipartFile resume,
            @RequestPart(required = false) MultipartFile coverLetter,
            @RequestPart(required = false) MultipartFile portfolio,
            @RequestPart(required = false) MultipartFile experience,
            @RequestPart(required = false) MultipartFile photo,
            @Parameter(description = "공통 칸 지원서(ApplicationContent) JSON. 지원서 구성이 있는 공고만 받는다")
            @RequestParam(required = false) String content,
            @Parameter(description = "제출 전 파일 읽기 ID. 마감 뒤 늦은 제출을 받을 때 쓴다")
            @RequestParam(required = false) UUID readingId,
            @Parameter(description = "지원서를 조회하고 고칠 때 쓸 비밀번호(8~64자). 공통 칸 지원서만 받는다")
            @RequestParam(required = false) String password)
            throws IOException {
        return applications.submit(postingId, new ApplicationForm(name, email, phone, certificates, consentPrivacy,
                consentAi, upload(resume), upload(coverLetter), upload(portfolio), upload(experience), upload(photo),
                content(content), readingId, password));
    }

    /**
     * 지원자가 이메일과 비밀번호로 이 공고에 낸 지원서를 다시 연다. 로그인 없이 쓰는 공개 API다. 맞으면 세션 ID를 바꾸고 이
     * 공고의 지원서를 30분 동안 세션에 기억한다. 틀리면 이메일이 있든 없든 같은 401(INVALID_CREDENTIALS)이고, 5번 연달아
     * 틀리면 15분 동안 맞아도 열리지 않는다.
     */
    @PostMapping("/api/public/postings/{postingId}/applications/lookup")
    public MyApplication signIn(@PathVariable UUID postingId, @RequestBody SignInRequest request,
            HttpServletRequest http) {
        UUID applicationId = applications.signIn(postingId, request.email(), request.password());
        http.getSession(true);
        http.changeSessionId();
        http.getSession().setAttribute(sessionKey(postingId),
                applicationId + " " + Instant.now().plus(APPLICANT_SESSION).getEpochSecond());
        return applications.mine(postingId, applicationId);
    }

    /** 다시 연 지원서. 다시 열지 않았거나 30분이 지났으면 401(APPLICANT_SIGN_IN_REQUIRED)이다. */
    @GetMapping("/api/public/postings/{postingId}/applications/mine")
    public MyApplication mine(@PathVariable UUID postingId, HttpServletRequest http) {
        return applications.mine(postingId, signedIn(http, postingId));
    }

    /**
     * 다시 연 지원서를 고친다 (마감 전, 첫 전형 시작 전). 파일은 새로 올린 것만 원본을 바꾼다. 마감했거나 전형이 시작됐으면
     * 409(APPLICATION_LOCKED)다.
     */
    @PostMapping(path = "/api/public/postings/{postingId}/applications/mine",
            consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public MyApplication revise(@PathVariable UUID postingId, HttpServletRequest http,
            @Parameter(description = "고친 공통 칸 지원서(ApplicationContent) JSON") @RequestParam String content,
            @RequestPart(required = false) MultipartFile resume,
            @RequestPart(required = false) MultipartFile portfolio,
            @RequestPart(required = false) MultipartFile experience,
            @Parameter(description = "새로 올린 파일을 읽은 기록 ID") @RequestParam(required = false) UUID readingId)
            throws IOException {
        UUID applicationId = signedIn(http, postingId);
        ApplicationContent parsed = content(content);
        return applications.revise(postingId, applicationId,
                new ApplicationRevision(parsed, upload(resume), upload(portfolio), upload(experience), readingId));
    }

    /** 다시 연 지원서를 닫는다. 같은 기기를 다른 사람이 쓸 때를 위해 세션에서 지운다. */
    @PostMapping("/api/public/postings/{postingId}/applications/mine/sign-out")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void signOut(@PathVariable UUID postingId, HttpServletRequest http) {
        HttpSession session = http.getSession(false);
        if (session != null) {
            session.removeAttribute(sessionKey(postingId));
        }
    }

    /** 제출 전 파일 읽기 상태 (지원서 2단계). 지원자 화면이 읽기가 끝날 때까지 묻는다. 로그인 없이 쓴다. */
    @GetMapping("/api/public/postings/{postingId}/readings/{readingId}")
    public ReadingStatus reading(@PathVariable UUID postingId, @PathVariable UUID readingId) {
        return readings.status(postingId, readingId);
    }

    /** 블라인드 채용 지원서의 학교 이름 확인. 제출 전에 지원자에게 알리고, 제출을 막지는 않는다. 로그인 없이 쓴다. */
    @PostMapping(path = "/api/public/postings/{postingId}/applications/school-check",
            consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public SchoolCheck checkSchools(@PathVariable UUID postingId, @RequestPart(required = false) MultipartFile resume,
            @RequestPart(required = false) MultipartFile coverLetter,
            @RequestPart(required = false) MultipartFile portfolio,
            @RequestPart(required = false) MultipartFile experience)
            throws IOException {
        return applications.checkSchools(postingId, upload(resume), upload(coverLetter), upload(portfolio),
                upload(experience));
    }

    /** 접수 현황의 지원자 목록 (PST-03). */
    @GetMapping("/api/recruitments/{recruitmentId}/applications")
    public ApplicationPage list(AuthenticatedMember member, @PathVariable UUID recruitmentId,
            @RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "20") int size) {
        return applications.page(member.companyId(), recruitmentId, page, size);
    }

    /** 분석에 실패한 지원서를 다시 분석한다 (NFR-05). 결과는 분석이 끝나면 지원자 목록에 반영된다. */
    @PostMapping("/api/recruitments/{recruitmentId}/applications/{applicationId}/analysis")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public void retryAnalysis(AuthenticatedMember member, @PathVariable UUID recruitmentId,
            @PathVariable UUID applicationId) {
        applications.retryAnalysis(member.companyId(), recruitmentId, applicationId);
    }

    @GetMapping("/api/recruitments/{recruitmentId}/applications/{applicationId}/documents/{type}")
    public ResponseEntity<byte[]> document(AuthenticatedMember member, @PathVariable UUID recruitmentId,
            @PathVariable UUID applicationId, @PathVariable DocumentType type) {
        FileContent content = applications.documentContent(member.companyId(), recruitmentId, applicationId, type);
        return ResponseEntity.ok()
                .contentType(MediaType.APPLICATION_PDF)
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.inline()
                        .filename(content.info().originalName(), StandardCharsets.UTF_8).build().toString())
                .body(content.bytes());
    }

    @GetMapping("/api/recruitments/{recruitmentId}/applications/{applicationId}/photo")
    public ResponseEntity<byte[]> photo(AuthenticatedMember member, @PathVariable UUID recruitmentId,
            @PathVariable UUID applicationId) {
        ApplicationPhoto content = applications.photoContent(member.companyId(), recruitmentId, applicationId);
        return ResponseEntity.ok().contentType(MediaType.parseMediaType(content.contentType()))
                .header(HttpHeaders.CACHE_CONTROL, "private, no-store")
                .header("X-Example-Photo", Boolean.toString(content.example()))
                .header("X-Content-Type-Options", "nosniff").body(content.bytes());
    }

    /** 세션에 기억한 이 공고의 지원서. 없거나 시간이 지났으면 401이다. */
    private static UUID signedIn(HttpServletRequest http, UUID postingId) {
        HttpSession session = http.getSession(false);
        Object value = session == null ? null : session.getAttribute(sessionKey(postingId));
        if (value instanceof String remembered) {
            UUID applicationId = remembered(remembered);
            if (applicationId != null) {
                return applicationId;
            }
            session.removeAttribute(sessionKey(postingId));
        }
        throw new ApiException(HttpStatus.UNAUTHORIZED, "APPLICANT_SIGN_IN_REQUIRED",
                "Sign in with the email and password of the application.");
    }

    /** "지원서ID 만료초" 값의 지원서 ID. 시간이 지났거나 읽을 수 없으면 null이다. */
    private static UUID remembered(String value) {
        String[] parts = value.split(" ", 2);
        try {
            return parts.length == 2 && Instant.now().getEpochSecond() < Long.parseLong(parts[1])
                    ? UUID.fromString(parts[0]) : null;
        } catch (IllegalArgumentException exception) {
            return null;
        }
    }

    private static String sessionKey(UUID postingId) {
        return "hiremate.applicant." + postingId;
    }

    /** 지원서를 다시 열 때 보내는 이메일과 비밀번호. 비밀번호는 로그에 남지 않게 가린다. */
    public record SignInRequest(String email, String password) {

        @Override
        public String toString() {
            return "SignInRequest[email=" + email + "]";
        }
    }

    /** 공통 칸 지원서 JSON. 없으면 null이고, 읽을 수 없으면 INVALID_INPUT이다. */
    private ApplicationContent content(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        try {
            return json.readValue(value, ApplicationContent.class);
        } catch (JacksonException exception) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Invalid application content.");
        }
    }

    private static ApplicationForm.Upload upload(MultipartFile file) throws IOException {
        return file == null || file.isEmpty() ? null : new ApplicationForm.Upload(file.getOriginalFilename(),
                file.getBytes());
    }
}
