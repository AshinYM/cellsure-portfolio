package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.version.entity.Ledger;

/** API 명세 공통 스키마 Ledger */
public record LedgerResponse(
        Long ledgerId,
        Long organizationId,
        Long templateId,
        int ledgerPlanningYear,
        Long planReviewEventId,
        Long currentReviewEventId,
        String ledgerName,
        OffsetDateTime ledgerUpdatedAt,
        int ledgerRowVersion) {

    public static LedgerResponse from(Ledger ledger) {
        return new LedgerResponse(
                ledger.getId(),
                ledger.getOrganizationId(),
                ledger.getTemplateId(),
                ledger.getPlanningYear(),
                ledger.getPlanReviewEventId(),
                ledger.getCurrentReviewEventId(),
                ledger.getName(),
                ledger.getUpdatedAt(),
                ledger.getRowVersion());
    }
}
