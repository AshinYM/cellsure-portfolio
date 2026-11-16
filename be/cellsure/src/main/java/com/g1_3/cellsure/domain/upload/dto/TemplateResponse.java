package com.g1_3.cellsure.domain.upload.dto;

import java.time.OffsetDateTime;

/** 공통 스키마 Template(ERD templates) */
public record TemplateResponse(
        Long templateId,
        String templateKey,
        String templateName,
        String templateSubjectKind,
        boolean templateActive,
        String templateWorkflowScope,
        OffsetDateTime templateUpdatedAt,
        int templateRowVersion) {
}
