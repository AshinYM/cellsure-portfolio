package com.g1_3.cellsure.domain.reason.dto;

import java.util.List;

/**
 * API 명세 공통 스키마 ReasonView. revisions는 모든 개정(원문·정리본)이고,
 * links와 account_amounts는 가장 최근 원문 개정 기준이다.
 */
public record ReasonView(
        GapReasonResponse reason,
        List<ReasonRevisionResponse> revisions,
        List<ReasonGapResponse> links,
        List<AccountAmountResponse> accountAmounts) {
}
