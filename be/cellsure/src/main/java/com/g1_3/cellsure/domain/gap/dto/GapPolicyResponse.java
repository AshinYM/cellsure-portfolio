package com.g1_3.cellsure.domain.gap.dto;

import java.math.BigDecimal;
import java.time.OffsetDateTime;

import tools.jackson.databind.JsonNode;

import com.g1_3.cellsure.domain.gap.service.GapPolicy;

/** API 명세 공통 스키마 GapPolicy. 예외·Ping 규칙은 물리 구조가 미결(D-18)이라 저장된 JSON을 그대로 낸다. */
public record GapPolicyResponse(
        Long gapPolicyId,
        int gapPolicyRevisionNo,
        BigDecimal gapPolicyRateThreshold,
        BigDecimal gapPolicyAmountThreshold,
        String gapPolicyThresholdOperator,
        JsonNode gapPolicyExceptionRules,
        JsonNode gapPolicyPingRules,
        Long appUserId,
        OffsetDateTime gapPolicyCreatedAt) {

    public GapPolicy toPolicy() {
        return new GapPolicy(gapPolicyRateThreshold, gapPolicyAmountThreshold, gapPolicyThresholdOperator);
    }
}
