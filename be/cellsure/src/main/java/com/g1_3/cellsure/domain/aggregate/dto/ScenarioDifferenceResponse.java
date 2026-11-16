package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 ScenarioDifference. differences의 금액은 오른쪽 - 왼쪽이고 승인분·조정분을 따로 뺀다. */
public record ScenarioDifferenceResponse(ScenarioViewResponse left, ScenarioViewResponse right,
        List<AggregateValueResponse> differences) {

    public ScenarioDifferenceResponse {
        differences = List.copyOf(differences);
    }
}
