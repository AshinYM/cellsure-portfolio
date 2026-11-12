package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;

/** API 명세 공통 스키마 ReviewEvent */
public record ReviewEventResponse(
        Long reviewEventId,
        Long documentVersionId,
        Long parseRunId,
        ReviewAction reviewEventAction,
        WorkflowStatus reviewEventFromStatus,
        WorkflowStatus reviewEventToStatus,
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
