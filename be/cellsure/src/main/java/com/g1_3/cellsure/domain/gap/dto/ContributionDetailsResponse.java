package com.g1_3.cellsure.domain.gap.dto;

import java.util.List;

import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.version.dto.CellResponse;

/** API-GP-05 응답(공통 스키마 Details) */
public record ContributionDetailsResponse(List<ContributionResponse> contributions, List<CellResponse> cells,
        List<DataRowResponse> rows) {

    public ContributionDetailsResponse {
        contributions = List.copyOf(contributions);
        cells = List.copyOf(cells);
        rows = List.copyOf(rows);
    }
}
