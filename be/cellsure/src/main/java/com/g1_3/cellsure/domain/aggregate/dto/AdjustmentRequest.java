package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 AdjustmentInput. 월별 전사 총액 개정의 전체 구성(계정별 아님, 11/9). 금액은 Decimal 문자열이다. */
public record AdjustmentRequest(List<Item> items) {

    public record Item(String adjustmentItemPeriodMonth, String adjustmentItemAmount, String adjustmentItemReason) {
    }
}
