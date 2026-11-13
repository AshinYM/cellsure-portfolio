package com.g1_3.cellsure.domain.parse.model;

/** 줄의 계정. 예산코드로 찾은 계정명, 또는 매출처럼 라벨만 있는 경우 라벨(budgetCode는 null). */
public record RowAccount(String budgetCode, String accountName) {
}
