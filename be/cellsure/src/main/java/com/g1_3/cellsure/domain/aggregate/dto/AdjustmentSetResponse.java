package com.g1_3.cellsure.domain.aggregate.dto;

import java.time.OffsetDateTime;

/** API 명세 AdjustmentSet. 회차의 Contingency 개정 하나(입력자·시각) */
public record AdjustmentSetResponse(
        Long adjustmentSetId,
        Long collectionCycleId,
        int adjustmentSetRevisionNo,
        Long appUserId,
        OffsetDateTime adjustmentSetCreatedAt) {
}
