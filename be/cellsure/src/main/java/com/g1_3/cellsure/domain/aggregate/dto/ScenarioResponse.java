package com.g1_3.cellsure.domain.aggregate.dto;

import java.time.OffsetDateTime;

/** API 명세 Scenario */
public record ScenarioResponse(
        Long scenarioId,
        Long collectionCycleId,
        Long templateId,
        Long adjustmentSetId,
        String scenarioName,
        String scenarioValidityStatus,
        Long appUserId,
        OffsetDateTime scenarioCreatedAt,
        OffsetDateTime scenarioUpdatedAt,
        int scenarioRowVersion) {
}
