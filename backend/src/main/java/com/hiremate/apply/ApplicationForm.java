package com.hiremate.apply;

import java.util.UUID;

/**
 * 공통 지원서 (기획 v7 §7). 파일이 없으면 null이다.
 * 지원서 구성이 있는 공고는 content(공통 칸 지원서)를 받고 자기소개서 PDF와 certificates는 받지 않는다.
 * 구성이 없는 공고는 content 없이 PDF 이력서 · 자기소개서를 받는다.
 * readingId는 제출 전에 올린 파일을 AI가 읽은 기록이다. 없으면 null이고, 마감 뒤 늦은 제출을 받을 때 쓴다.
 * password는 지원자가 나중에 지원서를 조회하고 고칠 때 쓴다. 공통 칸 지원서만 받고(8~64자), 해시만 저장한다.
 */
public record ApplicationForm(String name, String email, String phone, String certificates, boolean consentPrivacy,
        boolean consentAi, Upload resume, Upload coverLetter, Upload portfolio, Upload experience,
        Upload photo, ApplicationContent content, UUID readingId, String password) {

    public record Upload(String fileName, byte[] content) {
    }

    /** 비밀번호는 로그에 남지 않게 가린다. */
    @Override
    public String toString() {
        return "ApplicationForm[name=" + name + ", email=" + email + ", readingId=" + readingId + "]";
    }
}
