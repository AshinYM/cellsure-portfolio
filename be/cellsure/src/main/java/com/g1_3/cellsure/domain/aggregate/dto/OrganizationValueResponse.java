package com.g1_3.cellsure.domain.aggregate.dto;

import java.math.BigDecimal;

/** API 명세 Aggregate.organization_values 한 줄(UI-13). 원장 × 월 × 계정 × 값 유형별 승인분이고 Contingency는 없다. */
public record OrganizationValueResponse(
        Long ledgerId,
        String periodMonth,
        String accountKey,
        String valueType,
        BigDecimal approvedAmount) {
}
