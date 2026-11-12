package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.version.entity.ReviewEvent;

/** API 명세 공통 스키마 ReviewEvent */
public record ReviewEventResponse(
        Long reviewEventId,
        Long documentVersionId,
        Long parseRunId,
        String reviewEventAction,
        String reviewEventFromStatus,
        String reviewEventToStatus,
        Long previousApprovalReviewEventId,
        Long revokedReviewEventId,
        String reviewEventReviewComment,
        Long appUserId,
        OffsetDateTime reviewEventActedAt) {

    public static ReviewEventResponse from(ReviewEvent event) {
        return new ReviewEventResponse(
                event.getId(),
                event.getDocumentVersionId(),
                event.getParseRunId(),
                event.getAction(),
                event.getFromStatus(),
                event.getToStatus(),
                event.getPreviousApprovalReviewEventId(),
                event.getRevokedReviewEventId(),
                event.getReviewComment(),
                event.getAppUserId(),
                event.getActedAt());
    }
}
