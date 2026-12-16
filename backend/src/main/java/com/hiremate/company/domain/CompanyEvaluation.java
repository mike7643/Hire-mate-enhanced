package com.hiremate.company.domain;

import com.hiremate.company.AreaWeights;
import com.hiremate.company.ImportanceMarks;

/** 회사 평가 기준의 저장 모양. talents는 인재상 제목으로 가리키고, 보통인 인재상은 적지 않는다. */
public record CompanyEvaluation(AreaWeights areas, ImportanceMarks talents) {

    static final CompanyEvaluation DEFAULT = new CompanyEvaluation(AreaWeights.DEFAULT, ImportanceMarks.NONE);
}
