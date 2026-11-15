package com.g1_3.cellsure.domain.reason.service;

import java.math.BigDecimal;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;

/**
 * 소명에 연결할 갭 셀과 검사·금액 요약에 필요한 값.
 * 계정·단위는 이번 제출 셀에서, 없어진 줄이면 기준 셀에서 읽는다.
 */
public record ReasonCell(
        Long gapCellId,
        Long documentVersionId,
        ComparisonKind comparisonKind,
        boolean exceedsThreshold,
        BigDecimal deltaValue,
        String accountKey,
        String unitCode) {
}
