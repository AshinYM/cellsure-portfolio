package com.g1_3.cellsure.domain.parse.model;

/** 값 유형(ERD cell_values.cell_value_value_type). 머리글 라벨은 계획·실적·추정이다. */
public enum ValueType {
    PLAN("계획"),
    ACTUAL("실적"),
    ESTIMATE("추정");

    private final String label;

    ValueType(String label) {
        this.label = label;
    }

    public String label() {
        return label;
    }
}
