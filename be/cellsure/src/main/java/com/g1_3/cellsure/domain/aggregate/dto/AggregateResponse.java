package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/**
 * API-AG-01 응답.
 * shortcut: adjustmentSet은 Contingency 저장(CELL-94)이 생기기 전까지 항상 null이다. CELL-94에서 AdjustmentSet 타입으로 바꾼다.
 */
public record AggregateResponse(List<UsedVersionResponse> usedVersions, List<AggregateValueResponse> values,
        Object adjustmentSet) {

    public AggregateResponse {
        usedVersions = List.copyOf(usedVersions);
        values = List.copyOf(values);
    }
}
