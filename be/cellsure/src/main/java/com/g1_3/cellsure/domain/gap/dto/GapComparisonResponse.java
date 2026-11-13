package com.g1_3.cellsure.domain.gap.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;

/** API 명세 공통 스키마 GapComparison */
public record GapComparisonResponse(
        Long gapComparisonId,
        Long cycleTargetId,
        Long currentParseRunId,
        Long baselineParseRunId,
        ComparisonKind gapComparisonComparisonKind,
        String gapComparisonEngineVersion,
        OffsetDateTime gapComparisonCreatedAt) {

    public static GapComparisonResponse from(GapComparison comparison) {
        return new GapComparisonResponse(
                comparison.getId(),
                comparison.getCycleTargetId(),
                comparison.getCurrentParseRunId(),
                comparison.getBaselineParseRunId(),
                comparison.getComparisonKind(),
                comparison.getEngineVersion(),
                comparison.getCreatedAt());
    }
}
