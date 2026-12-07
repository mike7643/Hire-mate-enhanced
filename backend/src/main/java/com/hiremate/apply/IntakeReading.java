package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * 제출 전 파일 읽기(intake/read)의 결과. 지원자가 올린 이력서 · 포트폴리오를 읽어 채운 칸과, 지원자에게 물어볼 점이다.
 *
 * @param documents 올린 파일마다 쪽 수와 읽었는지
 * @param doubts 물어볼 점. ai가 만들고 다시 읽는 모양이라 backend는 들여다보지 않고 보관했다 확인 대화를 시작할 때 넘긴다.
 *     항목마다 id가 있다
 */
public record IntakeReading(List<ReadDocument> documents, IntakeSlots slots, List<JsonNode> doubts) {

    public IntakeReading {
        documents = documents == null ? List.of() : List.copyOf(documents);
        slots = slots == null ? IntakeSlots.empty() : slots;
        doubts = doubts == null ? List.of() : List.copyOf(doubts);
    }

    /** type은 RESUME · PORTFOLIO다. read가 false면 그 파일은 읽지 못했다. */
    public record ReadDocument(DocumentType type, int pages, boolean read) {
    }
}
