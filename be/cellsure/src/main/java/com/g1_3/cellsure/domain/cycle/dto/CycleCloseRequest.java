package com.g1_3.cellsure.domain.cycle.dto;

/** API-SY-05·06 회차 마감·재개 요청. 화면이 읽은 row_version과 사유(1~500자). */
public record CycleCloseRequest(Integer collectionCycleRowVersion, String reason) {
}
