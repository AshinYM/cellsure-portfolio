package com.g1_3.cellsure.domain.version.dto;

/** API-RV-03 요청. 반려 사유는 필수다(FR-M3-13). */
public record RejectionRequest(Long parseRunId, String reviewEventReviewComment, Integer documentVersionRowVersion) {
}
