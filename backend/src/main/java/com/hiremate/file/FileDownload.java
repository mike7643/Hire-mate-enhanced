package com.hiremate.file;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import org.springframework.core.io.InputStreamResource;
import org.springframework.core.io.InputStreamSource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;

/**
 * 브라우저에 내려 줄 파일. 권한 확인은 만든 쪽(FileService를 부른 업무 서비스)이 끝냈다.
 * 비공개 S3에 있으면 redirect에 짧은 서명 주소가 있어 브라우저가 backend를 거치지 않고 받는다.
 * 서명 주소가 없는 저장소(로컬 디스크)면 redirect는 null이고 source를 열어 흘려보낸다. 파일을 메모리에 통째로 올리지 않는다.
 */
public record FileDownload(StoredFileInfo info, URI redirect, InputStreamSource source) {

    /** 브라우저 안에서 여는 응답. 서명 주소가 있으면 그 주소로 넘긴다. */
    public ResponseEntity<Resource> inline() {
        if (redirect != null) {
            return ResponseEntity.status(HttpStatus.FOUND).location(redirect)
                    .cacheControl(CacheControl.noStore()).build();
        }
        return ResponseEntity.ok()
                .contentType(MediaType.parseMediaType(info.contentType()))
                .contentLength(info.size())
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition(info.originalName()))
                .body(new InputStreamResource(source));
    }

    static String disposition(String fileName) {
        return ContentDisposition.inline().filename(fileName, StandardCharsets.UTF_8).build().toString();
    }
}
