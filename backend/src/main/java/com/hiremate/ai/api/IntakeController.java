package com.hiremate.ai.api;

import com.hiremate.ai.application.ChatStatus;
import com.hiremate.ai.application.IntakeAnswer;
import com.hiremate.ai.application.IntakeInput;
import com.hiremate.ai.application.IntakeService;
import com.hiremate.ai.application.IntakeTurnResult;
import com.hiremate.apply.ApplicationForm;
import com.hiremate.apply.IntakeSlots;
import com.hiremate.global.ApiException;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Executor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

/**
 * 지원서 2단계 (지원자 화면). 제출 전에 올린 파일을 AI가 읽어 칸을 채우고, AI 확인 패널의 대화로 칸을 확인하고 고친다.
 * 로그인 없이 쓰는 공개 API다. 지원서 제출은 지원 접수 API로 지원자가 직접 한다.
 *
 * <p>확인 대화는 SSE로 답한다. 처리 중 단계(status)를 먼저 보내고 done에 결과를 보낸다. 실패는 error 이벤트다.
 * 입력이 틀리거나 공고가 접수 중이 아니면 스트림을 열기 전에 오류 응답(JSON)으로 답한다.
 */
@RestController
public class IntakeController {

    private static final Logger log = LoggerFactory.getLogger(IntakeController.class);
    // 시간 제한 없음 (서블릿 규약에서 0 이하). 화면이 떠나면 연결 끊김으로 멈춘다
    private static final long NO_TIMEOUT = 0L;

    private final IntakeService service;
    private final Executor executor;

    public IntakeController(IntakeService service, @Qualifier("chatExecutor") Executor executor) {
        this.service = service;
        this.executor = executor;
    }

    /** 파일 읽기 시작. 읽기 상태는 GET /api/public/postings/{postingId}/readings/{readingId}로 본다. */
    @PostMapping(path = "/api/public/postings/{postingId}/readings", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ReadingStarted startReading(@PathVariable UUID postingId,
            @RequestPart(required = false) MultipartFile resume,
            @RequestPart(required = false) MultipartFile portfolio,
            @RequestPart(required = false) MultipartFile experience) throws IOException {
        return new ReadingStarted(service.startReading(postingId, upload(resume), upload(portfolio),
                upload(experience)));
    }

    @PostMapping("/api/public/postings/{postingId}/intake/turn")
    @ApiResponse(responseCode = "200", description = "SSE. status · done · error 이벤트",
            content = @Content(mediaType = MediaType.TEXT_EVENT_STREAM_VALUE, schema = @Schema(oneOf = {
                    ChatStatus.class, IntakeTurnResult.class, ChatController.ChatError.class})))
    public SseEmitter turn(@PathVariable UUID postingId, @Valid @RequestBody IntakeTurnRequest request) {
        IntakeService.Turn turn = service.prepare(postingId, request.session(), request.readingId(),
                request.slots(), request.answers(), request.input().kind(), request.input().text(),
                request.input().choices(), request.input().resolved());
        SseEmitter emitter = new SseEmitter(NO_TIMEOUT);
        executor.execute(() -> answer(emitter, postingId, turn));
        return emitter;
    }

    private void answer(SseEmitter emitter, UUID postingId, IntakeService.Turn turn) {
        EmitterProgress progress = new EmitterProgress(emitter);
        try {
            progress.sendQuietly("done", service.turn(turn, progress));
        } catch (UncheckedIOException gone) {
            log.info("Intake client disconnected before the answer: posting {}", postingId);
        } catch (ApiException exception) {
            progress.sendQuietly("error",
                    new ChatController.ChatError(exception.status().value(), exception.code()));
        } catch (RuntimeException exception) {
            log.error("Intake turn failed: posting {}", postingId, exception);
            progress.sendQuietly("error",
                    new ChatController.ChatError(HttpStatus.INTERNAL_SERVER_ERROR.value(), "INTERNAL_ERROR"));
        }
        emitter.complete();
    }

    private static ApplicationForm.Upload upload(MultipartFile file) throws IOException {
        return file == null || file.isEmpty() ? null : new ApplicationForm.Upload(file.getOriginalFilename(),
                file.getBytes());
    }

    public record ReadingStarted(UUID readingId) {
    }

    /**
     * 화면이 보내는 대화 한 번.
     *
     * @param session 지원서를 쓰는 화면 하나의 대화 ID
     * @param readingId 파일 읽기 ID. 파일 없이 쓰면 null이다
     */
    public record IntakeTurnRequest(@NotBlank @Size(max = 64) String session,
            @Schema(nullable = true) UUID readingId, @NotNull IntakeSlots slots,
            @NotNull @Size(max = 30) List<IntakeAnswer> answers, @NotNull @Valid Input input) {
    }

    /**
     * @param text MESSAGE의 글
     * @param choices PICK에서 고른 번호(1부터)
     * @param resolved START에서만. 이미 답한 물어볼 점 ID(대화를 잃고 다시 시작할 때)
     */
    public record Input(@NotNull IntakeInput.Kind kind, @Schema(nullable = true) @Size(max = 2000) String text,
            @Schema(nullable = true) @Size(max = 10) List<Integer> choices,
            @Schema(nullable = true) @Size(max = 50) List<String> resolved) {
    }
}
