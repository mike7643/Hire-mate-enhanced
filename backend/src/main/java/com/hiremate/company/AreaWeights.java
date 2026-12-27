package com.hiremate.company;

/**
 * 서류 전형 순서를 셀 때 영역마다 곱하는 무게. 세 값의 비만 뜻이 있다. 세 단계(AreaLevels)가 생기기 전에 게시한 공고에는
 * 그때 고정한 퍼센트가 이 모양으로 남아 있다. 새로 정하는 비중에는 쓰지 않는다.
 *
 * @param qualification 자격요건
 * @param preference 우대사항
 * @param talent 인재상
 */
public record AreaWeights(int qualification, int preference, int talent) {
}
