package com.hiremate.apply;

import com.hiremate.posting.DocumentType;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * 제출 전 파일 읽기(intake/read)의 결과. 지원자가 올린 이력서, 포트폴리오, 경험기술서를 읽어 채운 칸과, 지원자에게 물어볼 점,
 * 쪽별 파일 글이다.
 *
 * @param documents 올린 파일마다 쪽 수와 읽었는지
 * @param doubts 물어볼 점. ai가 만들고 다시 읽는 모양이라 backend는 들여다보지 않고 보관했다 확인 대화를 시작할 때 넘긴다.
 *     항목마다 id가 있다
 * @param texts 파일마다 쪽별 글. 확인 대화가 파일에서 다시 찾을 때 쓰도록 대화 턴마다 ai 서버에 넘긴다. 지원자 화면이 보는
 *     읽기 상태에는 넣지 않는다. 파일 글이 생기기 전의 기록이면 빈 목록이다
 */
public record IntakeReading(List<ReadDocument> documents, IntakeSlots slots, List<JsonNode> doubts,
        List<FileText> texts) {

    public IntakeReading {
        documents = documents == null ? List.of() : List.copyOf(documents);
        slots = slots == null ? IntakeSlots.empty() : slots;
        doubts = doubts == null ? List.of() : List.copyOf(doubts);
        texts = texts == null ? List.of() : List.copyOf(texts);
    }

    /** type은 RESUME · PORTFOLIO · EXPERIENCE다. read가 false면 그 파일은 읽지 못했다. */
    public record ReadDocument(DocumentType type, int pages, boolean read) {
    }

    /** 파일 하나의 쪽별 글. type은 RESUME, PORTFOLIO, EXPERIENCE 가운데 하나다. */
    public record FileText(DocumentType type, List<PageText> pages) {

        public FileText {
            pages = pages == null ? List.of() : List.copyOf(pages);
        }
    }

    /** 한 쪽의 글. 쪽 번호(number)는 1부터다. 글자 위치나 배치는 두지 않는다. */
    public record PageText(int number, String text) {
    }
}
