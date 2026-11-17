package com.g1_3.cellsure.domain.aggregate.dto;

/** API 명세 ScenarioVersion. 저장 시점 원장의 현재 반영 승인 사건 */
public record ScenarioVersionResponse(Long scenarioVersionId, Long scenarioId, Long ledgerId, Long reviewEventId) {
}
