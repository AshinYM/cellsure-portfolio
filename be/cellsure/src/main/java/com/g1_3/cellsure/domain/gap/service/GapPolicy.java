package com.g1_3.cellsure.domain.gap.service;

import java.math.BigDecimal;

/**
 * 갭 판정에 쓰는 정책 값(gap_policies). 두 기준은 각각 꺼질 수 있다(null).
 * 결합은 AND·OR이고, 증감률을 쓸 수 없는 칸은 결합과 상관없이 금액 기준만 본다.
 */
public record GapPolicy(BigDecimal rateThreshold, BigDecimal amountThreshold, String thresholdOperator) {

    public static final String AND = "AND";
}
