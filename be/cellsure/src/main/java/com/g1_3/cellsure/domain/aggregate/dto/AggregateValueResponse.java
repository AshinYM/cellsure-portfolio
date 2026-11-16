package com.g1_3.cellsure.domain.aggregate.dto;

import java.math.BigDecimal;

/**
 * API 명세 AggregateValue. 같은 달에 계획·실적·추정이 함께 있어 value_type으로 나눈다(명세에 추가한 필드, 11/16 사용자 결정).
 * adjustmentAmount는 Contingency(CELL-94) 전까지 null이고, totalAmount는 승인분 + 조정분이다.
 */
public record AggregateValueResponse(
        String periodMonth,
        String accountKey,
        String valueType,
        BigDecimal approvedAmount,
        BigDecimal adjustmentAmount,
        BigDecimal totalAmount) {
}
