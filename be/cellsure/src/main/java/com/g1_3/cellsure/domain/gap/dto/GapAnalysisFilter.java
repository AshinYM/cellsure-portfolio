package com.g1_3.cellsure.domain.gap.dto;

import java.time.YearMonth;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;

/** API-GP-04·06 조회 조건. null이면 거르지 않는다. */
public record GapAnalysisFilter(long collectionCycleId, Long organizationId, String accountKey, YearMonth periodMonth,
        ComparisonKind comparisonKind) {
}
