package com.g1_3.cellsure.domain.reason.dto;

import java.math.BigDecimal;

/** API 명세 공통 스키마 AccountAmount. 금액 규칙을 적용할 수 없으면 amount는 null이다. */
public record AccountAmountResponse(String dataRowAccountKey, BigDecimal amount) {
}
