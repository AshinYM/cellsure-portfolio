package com.g1_3.cellsure.domain.upload.dto;

import tools.jackson.databind.JsonNode;

/** 공통 스키마 DataRow(ERD data_rows) */
public record DataRowResponse(
        Long dataRowId,
        Long parseRunId,
        Long versionSheetId,
        Long organizationId,
        int dataRowSourceRow,
        String dataRowBusinessKey,
        String dataRowAccountKey,
        String dataRowAccountPath,
        String dataRowRowRole,
        JsonNode dataRowDimensions,
        String dataRowCalculationBasis) {
}
