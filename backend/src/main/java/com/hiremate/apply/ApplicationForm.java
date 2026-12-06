package com.hiremate.apply;

/**
 * 공통 지원서 (기획 v7 §7). 파일이 없으면 null이다.
 * 지원서 구성이 있는 공고는 content(공통 칸 지원서)를 받고 자기소개서 PDF와 certificates는 받지 않는다.
 * 구성이 없는 공고는 content 없이 PDF 이력서 · 자기소개서를 받는다.
 */
public record ApplicationForm(String name, String email, String phone, String certificates, boolean consentPrivacy,
        boolean consentAi, Upload resume, Upload coverLetter, Upload portfolio, Upload photo,
        ApplicationContent content) {

    public record Upload(String fileName, byte[] content) {
    }
}
