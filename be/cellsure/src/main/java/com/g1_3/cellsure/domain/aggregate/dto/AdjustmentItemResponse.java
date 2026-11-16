package com.g1_3.cellsure.domain.aggregate.dto;

import java.math.BigDecimal;

/** API 명세 AdjustmentItem. 월별 전사 총액 가감이라 accountKey는 항상 null이다(11/9). */
public record AdjustmentItemResponse(
        Long adjustmentItemId,
        Long adjustmentSetId,
        String adjustmentItemPeriodMonth,
        String adjustmentItemAccountKey,
        BigDecimal adjustmentItemAmount,
        String adjustmentItemReason) {
}
