package com.g1_3.cellsure.domain.reason.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;

/** API 명세 공통 스키마 ReasonRevision */
public record ReasonRevisionResponse(
        Long reasonRevisionId,
        Long gapReasonId,
        int reasonRevisionRevisionNo,
        ReasonKind reasonRevisionReasonKind,
        Long basedOnReasonRevisionId,
        String reasonRevisionContent,
        Long appUserId,
        OffsetDateTime reasonRevisionWrittenAt,
        OffsetDateTime reasonRevisionSubmittedAt,
        OffsetDateTime reasonRevisionUpdatedAt,
        int reasonRevisionRowVersion) {

    public static ReasonRevisionResponse from(ReasonRevision revision) {
        return new ReasonRevisionResponse(
                revision.getId(),
                revision.getGapReasonId(),
                revision.getRevisionNo(),
                revision.getReasonKind(),
                revision.getBasedOnReasonRevisionId(),
                revision.getContent(),
                revision.getAppUserId(),
                revision.getWrittenAt(),
                revision.getSubmittedAt(),
                revision.getUpdatedAt(),
                revision.getRowVersion());
    }
}
