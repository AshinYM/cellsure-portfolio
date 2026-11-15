package com.g1_3.cellsure.domain.version.dto;

/** API-RV-04 요청. 철회 사유는 선택이다. */
public record RevocationRequest(Long revokedReviewEventId, String reviewEventReviewComment,
        Integer documentVersionRowVersion) {
}
