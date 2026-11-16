package com.g1_3.cellsure.domain.gap.dto;

import java.math.BigDecimal;

/** 공통 스키마 Contribution(ERD cell_contributions): 요약 셀에 더해진 세부 셀과 계수 */
public record ContributionResponse(Long cellContributionId, Long summaryCellValueId, Long detailCellValueId,
        BigDecimal cellContributionCoefficient) {
}
