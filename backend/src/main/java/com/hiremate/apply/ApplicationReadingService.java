package com.hiremate.apply;

import com.hiremate.apply.domain.ApplicationReading;
import com.hiremate.apply.domain.ApplicationReadingRepository;
import com.hiremate.file.PdfText;
import com.hiremate.global.ApiException;
import com.hiremate.job.JobQueue;
import com.hiremate.posting.ApplicationFormSpec;
import com.hiremate.posting.ApplicationTarget;
import com.hiremate.posting.ApplicationWindow;
import com.hiremate.posting.DocumentType;
import com.hiremate.posting.PostingService;
import com.hiremate.posting.PublicPostingView;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

/**
 * 제출 전 파일 읽기 (지원서 2단계). 지원자가 올린 이력서 · 포트폴리오 · 경험기술서를 AI 워커가 읽어 지원서 칸을 채우는 동안의 기록이다.
 * PDF 원본은 저장하지 않는다. 결과에는 채운 칸과 물어볼 점, 쪽별 파일 글이 함께 남는다. 채운 칸은 지원자 화면이 가져가고,
 * 물어볼 점과 파일 글은 확인 대화가 이 공고의 읽기에서 꺼내 ai 서버에 넘길 때만 쓴다(읽기 상태에는 내보내지 않는다).
 * 기록은 제출하거나 시작한 지 6시간이 지나면 통째로 지운다.
 *
 * <p>마감 전에 시작한 읽기가 마감 뒤에 끝나면 끝난 때부터 2시간 동안 그 지원자의 확인 대화와 제출을 받는다(늦은 제출).
 * 마감 뒤에는 새 읽기를 시작할 수 없다.
 */
@Service
public class ApplicationReadingService {

    public static final String JOB = "intake/read";

    private final ApplicationReadingRepository readings;
    private final PostingService postings;
    private final JobQueue jobs;
    private final JsonMapper json;

    public ApplicationReadingService(ApplicationReadingRepository readings, PostingService postings, JobQueue jobs,
            JsonMapper json) {
        this.readings = readings;
        this.postings = postings;
        this.jobs = jobs;
        this.json = json;
    }

    /**
     * 파일 읽기를 시작한다. 공고가 접수 중이고 지원서 구성이 파일을 받을 때만 시작한다. PDF에 글이 없는 스캔본도 AI가 쪽
     * 이미지로 읽으므로 그대로 맡긴다. 쪽이 하나도 없으면 바로 실패로 둔다.
     * 작업을 맡기는 쪽은 {@link #queued}, 바로 끝내면 {@link #complete}로 알린다.
     */
    @Transactional
    public OpenedReading open(UUID postingId, ApplicationForm.Upload resume, ApplicationForm.Upload portfolio,
            ApplicationForm.Upload experience) {
        ApplicationTarget target = postings.openTarget(postingId);
        if (target.form() == null || target.form().files() == ApplicationFormSpec.FilePolicy.NONE
                || resume == null && portfolio == null && experience == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Upload at least one file.");
        }
        List<IntakeReadRequest.File> files = new ArrayList<>();
        PdfText.Result resumeText = parsed(resume, DocumentType.RESUME, files);
        PdfText.Result portfolioText = parsed(portfolio, DocumentType.PORTFOLIO, files);
        PdfText.Result experienceText = parsed(experience, DocumentType.EXPERIENCE, files);
        Instant now = Instant.now();
        ApplicationReading reading = readings.save(new ApplicationReading(postingId, sha256(resume),
                resumeText == null ? 0 : resumeText.pageCount(), sha256(portfolio),
                portfolioText == null ? 0 : portfolioText.pageCount(), sha256(experience),
                experienceText == null ? 0 : experienceText.pageCount(), now));
        if (files.stream().allMatch(file -> file.pages().isEmpty())) {
            reading.fail(now);
            return new OpenedReading(reading.getId(), null);
        }
        return new OpenedReading(reading.getId(), new IntakeReadRequest(reading.getId(), target.companyId(),
                target.recruitmentId(), target.blind(), target.form(), files));
    }

    @Transactional
    public void queued(UUID readingId, UUID jobId) {
        readings.findLockedById(readingId).ifPresent(reading -> reading.queue(jobId));
    }

    /** 맡긴 작업(jobId)의 결과를 기록한다. 바로 끝낸 읽기는 jobId가 null이다. 지운 읽기나 다른 작업의 결과는 버린다. */
    @Transactional
    public void complete(UUID readingId, UUID jobId, IntakeReading result) {
        readings.findLockedById(readingId).filter(reading -> reading.awaits(jobId))
                .ifPresent(reading -> reading.complete(json.writeValueAsString(result), Instant.now()));
    }

    @Transactional
    public void fail(UUID readingId, UUID jobId) {
        readings.findLockedById(readingId).filter(reading -> reading.awaits(jobId))
                .ifPresent(reading -> reading.fail(Instant.now()));
    }

    /** 지원자 화면이 보는 읽기 상태. 공고가 마감됐어도 읽기 기록이 남아 있으면 답한다. */
    @Transactional(readOnly = true)
    public ReadingStatus status(UUID postingId, UUID readingId) {
        ApplicationReading reading = readings.findByIdAndPostingId(readingId, postingId)
                .orElseThrow(ApplicationReadingService::notFound);
        Instant now = Instant.now();
        ReadingStatus.Status status = reading.statusAt(now);
        ApplicationWindow window = postings.applicationWindow(postingId);
        Instant submitUntil = window.state() == PublicPostingView.State.OPEN ? null
                : graceUntil(window, reading, now).orElse(null);
        if (status == ReadingStatus.Status.READING) {
            // 파일이 여럿이면 워커가 한 파일을 다 읽을 때마다 채운 칸을 알린다. 화면은 그 칸을 먼저 보여 준다
            return progress(readingId).map(partial -> new ReadingStatus(status, partial.documents(), partial.slots(),
                    submitUntil)).orElseGet(() -> new ReadingStatus(status, List.of(), null, submitUntil));
        }
        if (status != ReadingStatus.Status.DONE) {
            return new ReadingStatus(status, List.of(), null, submitUntil);
        }
        IntakeReading result = result(reading);
        return new ReadingStatus(status, result.documents(), result.slots(), submitUntil);
    }

    /** 확인 대화 한 번의 공고와 읽기 결과. 공고가 접수 중이거나 이 읽기로 늦은 제출을 받는 동안이 아니면 409다. */
    @Transactional(readOnly = true)
    public IntakeContext context(UUID postingId, UUID readingId) {
        ApplicationWindow window = postings.applicationWindow(postingId);
        ApplicationReading reading = readingId == null ? null
                : readings.findByIdAndPostingId(readingId, postingId).orElse(null);
        if (!accepts(window, reading, Instant.now())) {
            throw notOpen();
        }
        if (window.target().form() == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "The posting has no application form.");
        }
        Optional<IntakeReading> result = Optional.ofNullable(reading)
                .filter(found -> found.statusAt(Instant.now()) == ReadingStatus.Status.DONE)
                .map(this::result);
        return new IntakeContext(window.target(), result.map(IntakeReading::doubts).orElse(List.of()),
                result.map(IntakeReading::documents).orElse(List.of()),
                result.map(IntakeReading::texts).orElse(List.of()));
    }

    /**
     * 지원서를 받을 공고. 접수 중이면 그대로, 마감했으면 같은 파일로 늦은 제출을 받는 동안의 읽기(readingId)가 있을 때만 준다.
     * 아니면 409다.
     */
    @Transactional(readOnly = true)
    public ApplicationTarget submitTarget(UUID postingId, UUID readingId, ApplicationForm.Upload resume,
            ApplicationForm.Upload portfolio, ApplicationForm.Upload experience) {
        ApplicationWindow window = postings.applicationWindow(postingId);
        if (window.state() == PublicPostingView.State.OPEN) {
            return window.target();
        }
        ApplicationReading reading = readingId == null ? null
                : readings.findByIdAndPostingId(readingId, postingId).orElse(null);
        if (reading == null || !reading.sameFiles(sha256(resume), sha256(portfolio), sha256(experience))
                || !accepts(window, reading, Instant.now())) {
            throw notOpen();
        }
        return window.target();
    }

    /** 제출을 마친 지원서의 읽기 기록을 지운다. */
    @Transactional
    public void finish(UUID postingId, UUID readingId) {
        if (readingId != null) {
            readings.findByIdAndPostingId(readingId, postingId).ifPresent(readings::delete);
        }
    }

    /** 시작한 지 6시간이 지난 읽기 기록을 지운다. */
    @Transactional
    public int cleanup(Instant now) {
        return readings.deleteStartedBefore(now.minus(ApplicationReading.KEEP));
    }

    private static boolean accepts(ApplicationWindow window, ApplicationReading reading, Instant now) {
        if (window.state() == PublicPostingView.State.OPEN) {
            return true;
        }
        return window.state() == PublicPostingView.State.CLOSED && reading != null
                && graceUntil(window, reading, now).isPresent();
    }

    private static Optional<Instant> graceUntil(ApplicationWindow window, ApplicationReading reading, Instant now) {
        return reading.submitUntil(window.closeAt(), window.closedAt()).filter(until -> !now.isAfter(until));
    }

    private Optional<IntakeReading> progress(UUID readingId) {
        return jobs.progress(JOB, readingId.toString()).flatMap(node -> {
            try {
                return Optional.of(json.treeToValue(node, IntakeReading.class));
            } catch (RuntimeException exception) {
                return Optional.empty();
            }
        });
    }

    private IntakeReading result(ApplicationReading reading) {
        return json.readValue(reading.getResult(), IntakeReading.class);
    }

    private static PdfText.Result parsed(ApplicationForm.Upload upload, DocumentType type,
            List<IntakeReadRequest.File> files) {
        if (upload == null) {
            return null;
        }
        PdfText.Result result = PdfText.parse(upload.content());
        files.add(new IntakeReadRequest.File(type, result.pages(), upload.content()));
        return result;
    }

    /** 파일 내용의 SHA-256. 파일이 없으면 null이다. */
    static String sha256(ApplicationForm.Upload upload) {
        if (upload == null) {
            return null;
        }
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(upload.content()));
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException(exception);
        }
    }

    private static ApiException notOpen() {
        return new ApiException(HttpStatus.CONFLICT, "POSTING_NOT_OPEN", "The posting is not open.");
    }

    private static ApiException notFound() {
        return new ApiException(HttpStatus.NOT_FOUND, "READING_NOT_FOUND", "Reading not found.");
    }
}
