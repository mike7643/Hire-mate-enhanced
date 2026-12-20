package com.hiremate.file.application;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.net.URI;
import java.util.Optional;

/** 파일 내용을 보관하는 저장소. 로컬 개발은 디스크, 운영은 비공개 S3를 쓴다. */
public interface FileStorage {

    void save(String key, byte[] content);

    byte[] load(String key);

    /** 파일을 통째로 읽지 않고 연다. 닫는 것은 부른 쪽이 한다. */
    default InputStream open(String key) {
        return new ByteArrayInputStream(load(key));
    }

    /**
     * 브라우저가 이 저장소에서 바로 받는 짧은 서명 주소. 응답의 형식과 파일 이름(Content-Disposition 값)을 주소에 담는다.
     * 서명 주소를 만들지 못하는 저장소는 빈 값이다.
     */
    default Optional<URI> signedUrl(String key, String contentType, String contentDisposition) {
        return Optional.empty();
    }

    void delete(String key);
}
