package com.g1_3.cellsure.domain.upload.dto;

import java.util.List;

import com.g1_3.cellsure.domain.version.dto.CellResponse;

/** API-UP-05·06 응답. 한 실행에 고정된 원본형 격자 조각이다. */
public record GridResponse(Long documentVersionId, Long parseRunId, List<SheetResponse> sheets,
        List<DataRowResponse> rows, List<CellResponse> cells) {

    public GridResponse {
        sheets = List.copyOf(sheets);
        rows = List.copyOf(rows);
        cells = List.copyOf(cells);
    }
}
