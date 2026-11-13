package com.g1_3.cellsure.domain.version.dto;

/** API-VE-04 응답. 기준 버전 = 승인 사건이 가리키는 버전과 그때 승인한 수치 실행이다. */
public record BaselineResponse(
        LedgerResponse ledger,
        ReviewEventResponse reviewEvent,
        DocumentVersionResponse version,
        ParseRunResponse parseRun) {
}
