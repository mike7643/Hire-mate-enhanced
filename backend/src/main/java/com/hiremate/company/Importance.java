package com.hiremate.company;

/** 평가 기준 한 줄(자격요건, 우대사항, 인재상)의 중요도와 영역 비중(AreaLevels)의 단계. 줄끼리, 영역끼리 무게의 비가 된다. */
public enum Importance {
    LOW(1), NORMAL(2), HIGH(3);

    private final int weight;

    Importance(int weight) {
        this.weight = weight;
    }

    public int weight() {
        return weight;
    }
}
