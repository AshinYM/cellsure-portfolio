package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 Aggregate. adjustmentSet은 반영한 Contingency 개정이고, 없으면 null이다. */
public record AggregateResponse(List<UsedVersionResponse> usedVersions, List<AggregateValueResponse> values,
        AdjustmentSetResponse adjustmentSet) {

    public AggregateResponse {
        usedVersions = List.copyOf(usedVersions);
        values = List.copyOf(values);
    }
}
