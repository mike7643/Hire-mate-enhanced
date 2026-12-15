package com.hiremate.apply;

import com.hiremate.posting.ApplicationTarget;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * 확인 대화 한 번에 필요한 공고와 읽기 결과. 공고가 접수 중이거나 늦은 제출을 받는 동안만 만든다.
 * 읽기 결과는 이 공고의 읽기에서만 꺼낸다.
 *
 * @param doubts 읽기에서 찾은 물어볼 점. 읽기가 없거나 끝나지 않았으면 빈 목록이다
 * @param documents 읽은 파일. 읽기가 없거나 끝나지 않았으면 빈 목록이다
 * @param texts 읽은 파일의 쪽별 글. 읽기가 없거나 끝나지 않았으면 빈 목록이다
 */
public record IntakeContext(ApplicationTarget target, List<JsonNode> doubts,
        List<IntakeReading.ReadDocument> documents, List<IntakeReading.FileText> texts) {
}
