package com.g1_3.cellsure.domain.version.dto;

/** API-RV-02 응답 */
public record ApprovalResponse(ReviewEventResponse event, DocumentVersionResponse version, LedgerResponse ledger) {
}
