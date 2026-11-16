package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 ScenarioView. 저장한 승인 구성·Contingency 개정으로 다시 계산한 집계를 함께 준다(FR-M4-04). */
public record ScenarioViewResponse(ScenarioResponse scenario, List<ScenarioVersionResponse> versions,
        AdjustmentResponse adjustment, AggregateResponse aggregate) {

    public ScenarioViewResponse {
        versions = List.copyOf(versions);
    }
}
