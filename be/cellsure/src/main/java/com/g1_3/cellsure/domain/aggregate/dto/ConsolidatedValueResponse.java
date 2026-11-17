package com.g1_3.cellsure.domain.aggregate.dto;

import java.math.BigDecimal;

/**
 * API 명세 ConsolidatedValue. AggregateValue처럼 같은 달의 계획·실적·추정을 valueType으로 나눈다.
 * 한쪽 값이 없으면 그쪽은 null이고, 연결은 있는 값의 단순 합이다(내부거래 소거 전).
 */
public record ConsolidatedValueResponse(
        String periodMonth,
        String accountKey,
        String valueType,
        BigDecimal separateAmount,
        BigDecimal subsidiaryAmount,
        BigDecimal consolidatedAmount) {
}
