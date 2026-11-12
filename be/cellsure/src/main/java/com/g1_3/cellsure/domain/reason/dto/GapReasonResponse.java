package com.g1_3.cellsure.domain.reason.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.reason.entity.GapReason;

/** API 명세 공통 스키마 Reason */
public record GapReasonResponse(
        Long gapReasonId,
        Long documentVersionId,
        Long appUserId,
        OffsetDateTime gapReasonCreatedAt) {

    public static GapReasonResponse from(GapReason reason) {
        return new GapReasonResponse(reason.getId(), reason.getDocumentVersionId(), reason.getAppUserId(),
                reason.getCreatedAt());
    }
}
