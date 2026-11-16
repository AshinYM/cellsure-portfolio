package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 ConsolidatedAggregate. 내부거래 소거 자료가 없어 intercompanyEliminationApplied는 항상 false다. */
public record ConsolidatedResponse(List<UsedVersionResponse> usedVersions, List<ConsolidatedValueResponse> values,
        boolean intercompanyEliminationApplied) {

    public ConsolidatedResponse {
        usedVersions = List.copyOf(usedVersions);
        values = List.copyOf(values);
    }
}
