package com.hiremate.ai.application;

import com.hiremate.apply.DocumentRereadService;
import com.hiremate.apply.DocumentTranscript;
import com.hiremate.global.ApiException;
import com.hiremate.job.JobFinished;
import com.hiremate.job.JobResult;
import com.hiremate.job.JobStatus;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.modulith.events.ApplicationModuleListener;
import org.springframework.stereotype.Service;
import tools.jackson.databind.json.JsonMapper;

/**
 * 글자를 읽지 못한 서류를 AI 워커에 다시 읽게 하고(application/transcribe) 결과를 기록한다. stub은 쪽 이미지를 읽을 모델이 없어
 * 요청을 받지 않는다.
 */
@Service
public class DocumentRereads {

    private static final Logger log = LoggerFactory.getLogger(DocumentRereads.class);

    private final DocumentRereadService documents;
    private final AiSettings settings;
    private final JsonMapper json;

    DocumentRereads(DocumentRereadService documents, AiSettings settings, JsonMapper json) {
        this.documents = documents;
        this.settings = settings;
        this.json = json;
    }

    public void request(UUID companyId, UUID recruitmentId, UUID applicationId) {
        if (settings.isStub(AiAgent.APPLICATION)) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "AI_UNAVAILABLE",
                    "Documents cannot be read again without the ai server.");
        }
        documents.request(companyId, recruitmentId, applicationId);
    }

    @ApplicationModuleListener
    void on(JobFinished event) {
        JobResult result = event.result();
        if (!DocumentRereadService.JOB.equals(result.type())) {
            return;
        }
        UUID applicationId = UUID.fromString(result.target());
        DocumentTranscript transcript = null;
        if (result.status() == JobStatus.DONE) {
            try {
                transcript = json.treeToValue(result.result(), DocumentTranscript.class);
            } catch (RuntimeException exception) {
                // 오류 글에는 읽지 못한 값이 실릴 수 있어 예외 종류만 남긴다
                log.warn("Transcript for {} could not be read: {}", applicationId,
                        exception.getClass().getSimpleName());
            }
        } else {
            log.warn("Documents of {} could not be read again: {}", applicationId, result.error());
        }
        if (transcript == null) {
            documents.fail(applicationId, result.jobId());
        } else {
            documents.complete(applicationId, result.jobId(), transcript);
        }
    }
}
