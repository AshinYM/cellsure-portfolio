package com.g1_3.cellsure.domain.upload.dto;

import tools.jackson.databind.JsonNode;

/** 공통 스키마 ReferenceCode(ERD reference_codes, 회색 칸 코드표) */
public record ReferenceCodeResponse(
        Long referenceCodeId,
        Long templateRevisionId,
        String referenceCodeCodeKind,
        String referenceCodeCodeValue,
        String referenceCodeLabel,
        Long parentReferenceCodeId,
        JsonNode referenceCodeAttributes) {
}
