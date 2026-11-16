package com.g1_3.cellsure.domain.upload.dto;

import java.time.OffsetDateTime;

import tools.jackson.databind.JsonNode;

/** 공통 스키마 TemplateRevision(ERD template_revisions) */
public record TemplateRevisionResponse(
        Long templateRevisionId,
        Long templateId,
        int templateRevisionRevisionNo,
        JsonNode templateRevisionMappingRules,
        String templateRevisionStatus,
        Long confirmedByAppUserId,
        OffsetDateTime templateRevisionConfirmedAt,
        JsonNode templateRevisionGapErrorRules,
        Long createdByAppUserId,
        OffsetDateTime templateRevisionCreatedAt) {
}
