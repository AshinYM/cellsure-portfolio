package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;

/** API 명세 공통 스키마 Version */
public record DocumentVersionResponse(
        Long documentVersionId,
        Long ledgerId,
        Long fileAssetId,
        Long cycleTargetId,
        int documentVersionVersionNo,
        Long comparisonBaselineReviewEventId,
        String documentVersionUploadComment,
        Integer documentVersionActualThroughMonth,
        WorkflowStatus documentVersionWorkflowStatus,
        Long appUserId,
        OffsetDateTime documentVersionCreatedAt,
        Long previousDocumentVersionId,
        Long supersededByDocumentVersionId,
        Long planBaselineReviewEventId,
        OffsetDateTime documentVersionUpdatedAt,
        int documentVersionRowVersion) {

    public static DocumentVersionResponse from(DocumentVersion version) {
        return new DocumentVersionResponse(
                version.getId(),
                version.getLedgerId(),
                version.getFileAssetId(),
                version.getCycleTargetId(),
                version.getVersionNo(),
                version.getComparisonBaselineReviewEventId(),
                version.getUploadComment(),
                version.getActualThroughMonth(),
                version.getWorkflowStatus(),
                version.getAppUserId(),
                version.getCreatedAt(),
                version.getPreviousDocumentVersionId(),
                version.getSupersededByDocumentVersionId(),
                version.getPlanBaselineReviewEventId(),
                version.getUpdatedAt(),
                version.getRowVersion());
    }
}
