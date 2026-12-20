package com.hiremate.file;

import com.hiremate.file.application.FileStorage;
import com.hiremate.file.domain.StoredFile;
import com.hiremate.file.domain.StoredFileRepository;
import com.hiremate.global.ApiException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** 파일을 기업 단위로 저장하고 읽는다. 다른 기업의 파일은 찾지 못한 것으로 다룬다. */
@Service
public class FileService {

    private static final Logger LOG = LoggerFactory.getLogger(FileService.class);

    private final StoredFileRepository files;
    private final FileStorage storage;

    public FileService(StoredFileRepository files, FileStorage storage) {
        this.files = files;
        this.storage = storage;
    }

    /** 저장한 트랜잭션이 롤백되면 저장소에 쓴 내용도 지운다. 파일 행 없이 내용만 남지 않게 한다. */
    @Transactional
    public StoredFileInfo store(UUID companyId, String originalName, String contentType, byte[] content) {
        StoredFile file = new StoredFile(companyId, originalName, contentType, content.length);
        after(TransactionSynchronization.STATUS_ROLLED_BACK, file);
        storage.save(file.getStorageKey(), content);
        return toInfo(files.save(file));
    }

    @Transactional
    public StoredFileInfo storePhoto(UUID companyId, String contentType, byte[] content) {
        return store(companyId, "photo", contentType, content);
    }

    /**
     * 더 쓰지 않는 파일을 지운다. 이 파일을 가리키던 행은 부르기 전에 지우거나 다른 파일로 바꿔 둔다.
     * 저장소의 내용은 커밋된 뒤에 지워, 롤백되면 파일이 그대로 남는다. 없는 파일이면 아무 일도 하지 않는다.
     */
    @Transactional
    public void delete(UUID companyId, UUID fileId) {
        if (fileId == null) {
            return;
        }
        files.findByIdAndCompanyId(fileId, companyId).ifPresent(file -> {
            // 가리키던 행의 변경을 먼저 보내야 외래 키에 걸리지 않는다
            files.flush();
            files.delete(file);
            after(TransactionSynchronization.STATUS_COMMITTED, file);
        });
    }

    /** 트랜잭션이 status로 끝나면 저장소에서 파일 내용을 지운다. 지우지 못해도 요청은 실패시키지 않는다. */
    private void after(int status, StoredFile file) {
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCompletion(int completed) {
                if (completed != status) {
                    return;
                }
                try {
                    storage.delete(file.getStorageKey());
                } catch (RuntimeException exception) {
                    LOG.error("Failed to remove stored file {}", file.getId(), exception);
                }
            }
        });
    }

    /** PDF만 받는다. 확장자, 형식 표시와 관계없이 파일 내용이 PDF가 아니면 400을 돌려준다. */
    @Transactional
    public StoredFileInfo storePdf(UUID companyId, String originalName, byte[] content) {
        if (content.length < 5 || !new String(content, 0, 5, StandardCharsets.US_ASCII)
                .equals("%PDF-")) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_FILE", "Only PDF files are allowed.");
        }
        String name = originalName == null || originalName.isBlank() ? "document.pdf" : originalName;
        return store(companyId, name, "application/pdf", content);
    }

    @Transactional(readOnly = true)
    public StoredFileInfo info(UUID companyId, UUID fileId) {
        return toInfo(find(companyId, fileId));
    }

    @Transactional(readOnly = true)
    public FileContent read(UUID companyId, UUID fileId) {
        StoredFile file = find(companyId, fileId);
        return new FileContent(toInfo(file), storage.load(file.getStorageKey()));
    }

    /** 브라우저에 내려 줄 파일. 저장한 이름으로 내려 준다. */
    @Transactional(readOnly = true)
    public FileDownload download(UUID companyId, UUID fileId) {
        return download(companyId, fileId, null);
    }

    /** 브라우저에 내려 줄 파일. fileName이 있으면 저장한 이름 대신 그 이름으로 내려 준다. */
    @Transactional(readOnly = true)
    public FileDownload download(UUID companyId, UUID fileId, String fileName) {
        StoredFile file = find(companyId, fileId);
        StoredFileInfo info = new StoredFileInfo(file.getId(), fileName == null ? file.getOriginalName() : fileName,
                file.getContentType(), file.getSizeBytes());
        String key = file.getStorageKey();
        return new FileDownload(info, storage.signedUrl(key, info.contentType(),
                FileDownload.disposition(info.originalName())).orElse(null), () -> storage.open(key));
    }

    /** 지원자와 무관한 시연용 사진을 비공개 저장소에서 읽는다. */
    public byte[] exampleApplicantPhoto(int index) {
        if (index < 0 || index >= 8) {
            throw new IllegalArgumentException("Invalid example photo index.");
        }
        return storage.load("example-applicants/" + index + ".png");
    }

    private StoredFile find(UUID companyId, UUID fileId) {
        return files.findByIdAndCompanyId(fileId, companyId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "FILE_NOT_FOUND", "File not found."));
    }

    private static StoredFileInfo toInfo(StoredFile file) {
        return new StoredFileInfo(file.getId(), file.getOriginalName(), file.getContentType(), file.getSizeBytes());
    }
}
