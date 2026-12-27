package com.hiremate.apply;

import java.util.List;
import java.util.UUID;

/** 쪽 이미지로 다시 읽은 서류의 글(application/transcribe의 결과). 보이는 글자만 옮긴 것이고 그림 설명은 없다. */
public record DocumentTranscript(List<Document> documents) {

    public DocumentTranscript {
        documents = List.copyOf(documents);
    }

    public record Document(UUID documentId, List<Page> pages) {

        public Document {
            pages = List.copyOf(pages);
        }
    }

    /** 한 쪽의 글. 쪽 번호(number)는 1부터다. */
    public record Page(int number, String text) {
    }
}
