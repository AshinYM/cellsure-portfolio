package com.g1_3.cellsure.domain.aggregate.dto;

/** API 명세 ScenarioInput. 원장별 버전·Contingency 개정은 고르지 않고 서버가 저장 시점 상태를 기록한다(11/9). */
public record ScenarioRequest(String scenarioName, Long collectionCycleId, Long templateId) {
}
