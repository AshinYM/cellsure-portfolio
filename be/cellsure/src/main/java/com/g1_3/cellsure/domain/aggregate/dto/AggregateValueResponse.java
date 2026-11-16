package com.g1_3.cellsure.domain.aggregate.dto;

import java.math.BigDecimal;

/**
 * API 명세 AggregateValue. 같은 달에 계획·실적·추정이 함께 있어 value_type으로 나눈다(명세에 추가한 필드, 11/16 사용자 결정).
 * 승인분 줄은 adjustmentAmount가 null이고, Contingency 줄은 월별 전사 총액이라 계정·값 유형·승인분이 null이다.
 * totalAmount는 승인분 + 조정분이다.
 */
public record AggregateValueResponse(
        String periodMonth,
        String accountKey,
        String valueType,
        BigDecimal approvedAmount,
        BigDecimal adjustmentAmount,
        BigDecimal totalAmount) {
}
