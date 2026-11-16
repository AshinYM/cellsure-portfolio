package com.g1_3.cellsure.domain.gap.dto;

import java.math.BigDecimal;

import com.g1_3.cellsure.domain.gap.entity.ChangeKind;
import com.g1_3.cellsure.domain.gap.entity.GapCell;

/** API 명세 공통 스키마 GapCell */
public record GapCellResponse(
        Long gapCellId,
        Long gapComparisonId,
        Long baselineCellValueId,
        Long currentCellValueId,
        String gapCellMatchKey,
        ChangeKind gapCellChangeKind,
        BigDecimal gapCellDeltaValue,
        BigDecimal gapCellDeltaRate,
        boolean gapCellExceedsThreshold) {

    public static GapCellResponse from(GapCell cell) {
        return new GapCellResponse(
                cell.getId(),
                cell.getGapComparisonId(),
                cell.getBaselineCellValueId(),
                cell.getCurrentCellValueId(),
                cell.getMatchKey(),
                cell.getChangeKind(),
                cell.getDeltaValue(),
                cell.getDeltaRate(),
                cell.isExceedsThreshold());
    }
}
