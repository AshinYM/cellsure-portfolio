package com.g1_3.cellsure.domain.gap.dto;

import java.util.List;

import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.version.dto.CellResponse;

/** API-GP-04 응답(공통 스키마 GapOverview). 갭이 가리키는 비교·셀·행만 함께 싣는다. */
public record GapOverviewResponse(List<GapComparisonResponse> comparisons, List<GapCellResponse> gaps,
        List<CellResponse> cells, List<DataRowResponse> rows) {

    public GapOverviewResponse {
        comparisons = List.copyOf(comparisons);
        gaps = List.copyOf(gaps);
        cells = List.copyOf(cells);
        rows = List.copyOf(rows);
    }
}
