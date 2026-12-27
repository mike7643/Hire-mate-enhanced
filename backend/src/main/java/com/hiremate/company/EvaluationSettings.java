package com.hiremate.company;

import java.util.List;

/**
 * 회사의 서류 평가 기준. 새 공고의 영역 비중은 이 값으로 시작하고, 인재상 중요도는 게시할 때 공고에 고정한다.
 *
 * @param levels 영역 비중
 * @param talents 지원자 순서에 쓰는 인재상 전부와 중요도 (CompanyService#factors 순서)
 */
public record EvaluationSettings(AreaLevels levels, List<TalentImportance> talents) {

    /**
     * 인재상 하나의 중요도.
     *
     * @param fromCompanyText 회사 소개, 조직 문화 글에서 AI가 뽑은 요소면 true, 설정에 적은 인재상이면 false
     */
    public record TalentImportance(String title, Importance importance, boolean fromCompanyText) {
    }

    public ImportanceMarks talentMarks() {
        return new ImportanceMarks(titles(Importance.HIGH), titles(Importance.LOW));
    }

    private List<String> titles(Importance importance) {
        return talents.stream().filter(talent -> talent.importance() == importance).map(TalentImportance::title)
                .toList();
    }
}
