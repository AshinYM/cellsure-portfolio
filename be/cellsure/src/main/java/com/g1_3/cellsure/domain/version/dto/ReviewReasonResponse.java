package com.g1_3.cellsure.domain.version.dto;

import com.g1_3.cellsure.domain.version.entity.ReviewReason;

/** API 명세 공통 스키마 ReviewReason */
public record ReviewReasonResponse(
        Long reviewReasonId,
        Long reviewEventId,
        Long gapReasonId,
        Long originalReasonRevisionId,
        Long planningReasonRevisionId) {

    public static ReviewReasonResponse from(ReviewReason reason) {
        return new ReviewReasonResponse(
                reason.getId(),
                reason.getReviewEventId(),
                reason.getGapReasonId(),
                reason.getOriginalReasonRevisionId(),
                reason.getPlanningReasonRevisionId());
    }
}
