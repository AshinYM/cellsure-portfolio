package com.g1_3.cellsure.domain.version.dto;

import java.math.BigDecimal;
import java.time.LocalDate;

/** API 명세 공통 스키마 Cell. 파서가 적재한 cell_values 한 칸이다. */
public record CellResponse(
        Long cellValueId,
        Long parseRunId,
        Long dataRowId,
        String cellValueSourceCell,
        LocalDate cellValuePeriodStart,
        LocalDate cellValuePeriodEnd,
        String cellValuePeriodKind,
        String cellValueValueType,
        String cellValueValueKind,
        String cellValueUnitCode,
        BigDecimal cellValueNormalizedValue,
        String cellValueRawValue,
        BigDecimal cellValueUnitMultiplier,
        String cellValueRecognitionStatus) {
}
