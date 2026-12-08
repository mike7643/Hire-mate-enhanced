package com.hiremate.apply.api;

import com.hiremate.apply.ApplicationContent;
import com.hiremate.apply.ApplicationForm;
import com.hiremate.apply.ApplicationPage;
import com.hiremate.apply.ApplicationPhoto;
import com.hiremate.apply.ApplicationReadingService;
import com.hiremate.apply.ApplicationService;
import com.hiremate.apply.ReadingStatus;
import com.hiremate.apply.SchoolCheck;
import com.hiremate.apply.SubmittedApplication;
import com.hiremate.file.FileContent;
import com.hiremate.global.ApiException;
import com.hiremate.global.AuthenticatedMember;
import com.hiremate.posting.DocumentType;
import io.swagger.v3.oas.annotations.Parameter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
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
            @RequestPart(required = false) MultipartFile portfolio, @RequestPart(required = false) MultipartFile photo,
            @Parameter(description = "공통 칸 지원서(ApplicationContent) JSON. 지원서 구성이 있는 공고만 받는다")
            @RequestParam(required = false) String content,
            @Parameter(description = "제출 전 파일 읽기 ID. 마감 뒤 늦은 제출을 받을 때 쓴다")
            @RequestParam(required = false) UUID readingId,
            @Parameter(description = "지원서를 조회하고 고칠 때 쓸 비밀번호(8~64자). 공통 칸 지원서만 받는다")
            @RequestParam(required = false) String password)
            throws IOException {
        return applications.submit(postingId, new ApplicationForm(name, email, phone, certificates, consentPrivacy,
                consentAi, upload(resume), upload(coverLetter), upload(portfolio), upload(photo), content(content),
                readingId, password));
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
            @RequestPart(required = false) MultipartFile portfolio)
            throws IOException {
        return applications.checkSchools(postingId, upload(resume), upload(coverLetter), upload(portfolio));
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
