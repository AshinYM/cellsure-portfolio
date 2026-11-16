package com.g1_3.cellsure.domain.upload.dto;

import tools.jackson.databind.JsonNode;

/** 공통 스키마 Sheet(ERD version_sheets) */
public record SheetResponse(
        Long versionSheetId,
        Long parseRunId,
        String versionSheetSheetName,
        int versionSheetSheetOrder,
        String versionSheetSheetRole,
        JsonNode versionSheetLayoutSnapshot) {
}
