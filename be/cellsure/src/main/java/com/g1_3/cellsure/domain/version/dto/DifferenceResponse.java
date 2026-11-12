package com.g1_3.cellsure.domain.version.dto;

import java.math.BigDecimal;

/**
 * API 명세 공통 스키마 Difference. 한쪽에만 있는 칸은 반대쪽이 null이고 delta도 null이다.
 * 결측을 0으로 채우지 않는다.
 */
public record DifferenceResponse(CellResponse leftCell, CellResponse rightCell, BigDecimal delta) {
}
