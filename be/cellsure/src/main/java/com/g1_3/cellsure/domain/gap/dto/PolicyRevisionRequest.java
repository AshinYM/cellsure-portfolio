package com.g1_3.cellsure.domain.gap.dto;

import java.math.BigDecimal;

/** API-GP-03 요청. 예외 규칙·Ping 규칙은 받지 않고 최신 개정의 값을 잇는다. */
public record PolicyRevisionRequest(BigDecimal gapPolicyRateThreshold, BigDecimal gapPolicyAmountThreshold,
        String gapPolicyThresholdOperator) {
}
