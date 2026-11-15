package com.g1_3.cellsure.domain.gap.service;

import java.math.BigDecimal;

import com.g1_3.cellsure.domain.gap.entity.ChangeKind;

/** 저장 전 셀 단위 갭 한 칸. */
public record GapCellDraft(
        String matchKey,
        Long baselineCellValueId,
        Long currentCellValueId,
        ChangeKind changeKind,
        BigDecimal deltaValue,
        BigDecimal deltaRate,
        boolean exceedsThreshold) {
}
