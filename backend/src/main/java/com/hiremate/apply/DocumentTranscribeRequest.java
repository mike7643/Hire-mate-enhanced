package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import java.util.List;
import java.util.UUID;

/** 글자를 읽지 못한 서류를 쪽 이미지로 다시 읽는 작업(application/transcribe)의 요청 본문. 글자가 없는 서류만 담는다. */
public record DocumentTranscribeRequest(List<Document> documents) {

    public DocumentTranscribeRequest {
        documents = List.copyOf(documents);
    }

    /**
     * @param pageCount PDF의 쪽 수. ai 워커가 1쪽부터 이 쪽까지 읽는다
     * @param content PDF 원본. JSON에서는 base64다
     */
    public record Document(UUID documentId, DocumentType type, int pageCount, byte[] content) {

        public Document {
            content = content.clone();
        }
    }
}
