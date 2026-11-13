package com.g1_3.cellsure.domain.reason.dto;

/** API-RV-01 요청. 화면이 기본값으로 불러온 원문 개정을 함께 보낸다. */
public record PlanningRevisionRequest(Long basedOnReasonRevisionId, String reasonRevisionContent) {
}
