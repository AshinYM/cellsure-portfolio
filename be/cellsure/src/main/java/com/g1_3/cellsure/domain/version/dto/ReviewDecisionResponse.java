package com.g1_3.cellsure.domain.version.dto;

/** API-RV-02 응답 */
public record ReviewDecisionResponse(ReviewEventResponse event, DocumentVersionResponse version, LedgerResponse ledger) {
}
