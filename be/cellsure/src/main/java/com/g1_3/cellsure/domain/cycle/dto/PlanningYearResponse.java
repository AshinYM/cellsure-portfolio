package com.g1_3.cellsure.domain.cycle.dto;

/** API-SY-07 계획연도 개설 결과. 이번 요청으로 새로 만든 개수다(이미 있던 것은 세지 않는다). */
public record PlanningYearResponse(int planningYear, int ledgersCreated, int cyclesCreated, int cycleTargetsCreated) {
}
