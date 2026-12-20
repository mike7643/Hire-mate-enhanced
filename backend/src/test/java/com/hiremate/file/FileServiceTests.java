package com.hiremate.file;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.hiremate.IntegrationTest;
import com.hiremate.company.CompanyService;
import com.hiremate.file.application.FileStorage;
import com.hiremate.global.ApiException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.transaction.support.TransactionTemplate;

class FileServiceTests extends IntegrationTest {

    @Autowired
    private FileService files;

    @Autowired
    private CompanyService companies;

    @Autowired
    private FileStorage storage;

    @Autowired
    private TransactionTemplate transactions;

    @Test
    @DisplayName("저장한 파일을 같은 기업에서 다시 읽는다")
    void storesAndReadsFileWithinCompany() {
        UUID companyId = companies.createCompany("파일 기업").companyId();
        byte[] content = "%PDF-1.4 test".getBytes(StandardCharsets.UTF_8);

        StoredFileInfo stored = files.store(companyId, "이력서.pdf", "application/pdf", content);
        FileContent read = files.read(companyId, stored.fileId());

        assertThat(read.bytes()).isEqualTo(content);
        assertThat(read.info().originalName()).isEqualTo("이력서.pdf");
        assertThat(read.info().size()).isEqualTo(content.length);
    }

    @Test
    @DisplayName("다른 기업의 파일은 찾지 못한다")
    void hidesFilesOfOtherCompanies() {
        UUID owner = companies.createCompany("소유 기업").companyId();
        UUID other = companies.createCompany("다른 기업").companyId();
        StoredFileInfo stored = files.store(owner, "a.pdf", "application/pdf", new byte[] {1});

        assertThatThrownBy(() -> files.read(other, stored.fileId()))
                .isInstanceOfSatisfying(ApiException.class,
                        error -> assertThat(error.code()).isEqualTo("FILE_NOT_FOUND"));
    }

    @Test
    @DisplayName("저장한 트랜잭션이 롤백되면 저장소에 쓴 내용도 지운다")
    void removesContentWhenTheStoringTransactionRollsBack() {
        UUID companyId = companies.createCompany("롤백 기업").companyId();

        StoredFileInfo stored = transactions.execute(status -> {
            status.setRollbackOnly();
            return files.store(companyId, "a.pdf", "application/pdf", new byte[] {1});
        });

        assertThatThrownBy(() -> storage.load(companyId + "/" + stored.fileId()))
                .isInstanceOf(UncheckedIOException.class);
    }

    @Test
    @DisplayName("지운 파일은 행과 저장소의 내용이 모두 없어지고, 지우는 트랜잭션이 롤백되면 그대로 남는다")
    void deletesRowAndContentAfterCommit() {
        UUID companyId = companies.createCompany("삭제 기업").companyId();
        StoredFileInfo stored = files.store(companyId, "a.pdf", "application/pdf", new byte[] {1});

        transactions.executeWithoutResult(status -> {
            files.delete(companyId, stored.fileId());
            status.setRollbackOnly();
        });
        assertThat(files.read(companyId, stored.fileId()).bytes()).containsExactly(1);

        files.delete(companyId, stored.fileId());

        assertThatThrownBy(() -> files.read(companyId, stored.fileId())).isInstanceOf(ApiException.class);
        assertThatThrownBy(() -> storage.load(companyId + "/" + stored.fileId()))
                .isInstanceOf(UncheckedIOException.class);
        files.delete(companyId, stored.fileId());
        files.delete(companyId, null);
    }

    @Test
    @DisplayName("서명 주소가 없는 저장소의 파일은 통째로 읽지 않고 흘려보내며, 이름을 주면 그 이름으로 내려 준다")
    void streamsDownloadsFromStorageWithoutSignedUrls() throws Exception {
        UUID companyId = companies.createCompany("내려받기 기업").companyId();
        byte[] content = "%PDF-1.4 test".getBytes(StandardCharsets.UTF_8);
        StoredFileInfo stored = files.store(companyId, "김가온_이력서.pdf", "application/pdf", content);

        FileDownload download = files.download(companyId, stored.fileId(), "1번 지원자_이력서.pdf");

        assertThat(download.redirect()).isNull();
        var response = download.inline();
        assertThat(response.getStatusCode().value()).isEqualTo(200);
        assertThat(response.getHeaders().getContentLength()).isEqualTo(content.length);
        assertThat(response.getHeaders().getContentDisposition().getFilename()).isEqualTo("1번 지원자_이력서.pdf");
        try (var body = response.getBody().getInputStream()) {
            assertThat(body.readAllBytes()).isEqualTo(content);
        }
    }

    @Test
    @DisplayName("서명 주소가 있으면 내용을 보내지 않고 그 주소로 넘긴다")
    void redirectsToTheSignedUrl() {
        URI signed = URI.create("https://files.example.com/key?X-Amz-Signature=abc");
        FileDownload download = new FileDownload(
                new StoredFileInfo(UUID.randomUUID(), "a.pdf", "application/pdf", 3), signed, () -> {
                    throw new IllegalStateException("must not be read");
                });

        var response = download.inline();

        assertThat(response.getStatusCode().value()).isEqualTo(302);
        assertThat(response.getHeaders().getLocation()).isEqualTo(signed);
        assertThat(response.getHeaders().getCacheControl()).isEqualTo("no-store");
        assertThat(response.getBody()).isNull();
    }
}
