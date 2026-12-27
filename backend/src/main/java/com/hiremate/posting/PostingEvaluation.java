package com.hiremate.posting;

import com.hiremate.company.AreaLevels;
import com.hiremate.company.AreaWeights;
import com.hiremate.company.ImportanceMarks;
import java.util.List;

/**
 * 공고의 서류 평가 비중과 중요도. 서류 전형의 지원자 순서에만 쓴다. 평가 기준(ScreeningRubric)과 달리 ai 서버로 보내지 않아
 * 값이 바뀌어도 판정은 그대로다. 게시하면 회사 설정의 값까지 채워 고정한다.
 *
 * @param levels 영역 비중. null이면 회사 설정을 따르는 작성 중 공고이거나, 퍼센트(areas)로 게시한 예전 공고다
 * @param qualifications 자격요건 줄의 중요도. 필수로 표시한 줄은 거르는 기준이라 두지 않는다 (보통으로 센다)
 * @param preferred 우대사항 줄의 중요도. 높음은 RequiredCriteria의 우대사항과 늘 같다 (면접 질문을 정리할 때 참고한다)
 * @param talents 게시할 때 고정한 인재상 중요도. 작성 중이면 null이다
 * @param areas 세 단계가 생기기 전에 게시한 공고가 고정한 퍼센트. 읽기만 하고 새로 쓰지 않는다. 그 밖의 공고는 null이다
 */
public record PostingEvaluation(AreaLevels levels, ImportanceMarks qualifications, ImportanceMarks preferred,
        ImportanceMarks talents, AreaWeights areas) {

    public PostingEvaluation {
        qualifications = qualifications == null ? ImportanceMarks.NONE : qualifications;
        preferred = preferred == null ? ImportanceMarks.NONE : preferred;
    }

    /** 공고에 있는 줄의 중요도만 남기고, 필수 표시에 맞춘다. */
    public PostingEvaluation within(PostingContent content, RequiredCriteria required) {
        List<String> optional = content.qualifications().stream()
                .filter(line -> !required.qualifications().contains(line)).toList();
        return new PostingEvaluation(levels, qualifications.within(optional),
                new ImportanceMarks(required.preferred(), preferred.low()).within(content.preferred()), talents,
                areas);
    }

    /** 정하지 않은 비중은 회사 설정으로 채우고 인재상 중요도를 함께 남긴다. */
    public PostingEvaluation frozen(AreaLevels companyLevels, ImportanceMarks companyTalents) {
        return new PostingEvaluation(levels == null ? companyLevels : levels, qualifications, preferred, companyTalents,
                null);
    }

    /** 게시한 공고의 순서를 셀 때 영역마다 곱하는 무게. 퍼센트로 게시한 예전 공고는 그 퍼센트다. */
    public AreaWeights weights() {
        return areas == null ? levels.weights() : areas;
    }
}
