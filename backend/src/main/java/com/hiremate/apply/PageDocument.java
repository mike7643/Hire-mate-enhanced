package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import java.util.List;

/**
 * 쪽마다 문서로 옮긴 포트폴리오나 경험기술서. AI가 쪽 이미지를 읽어 만들고 지원자가 원본과 견줘 고친다.
 * 칸에 나눠 넣지 않아 제목, 목록, 표와 그림 설명이 원본의 자리에 남는다.
 *
 * @param type PORTFOLIO 또는 EXPERIENCE
 */
public record PageDocument(DocumentType type, List<Page> pages) {

    public PageDocument {
        pages = pages == null ? List.of() : pages;
    }

    /** 쪽 하나의 글. 쪽 번호(number)는 1부터이고, 글은 PageMarkdown이 읽는 마크다운이다. */
    public record Page(int number, String text) {
    }
}
