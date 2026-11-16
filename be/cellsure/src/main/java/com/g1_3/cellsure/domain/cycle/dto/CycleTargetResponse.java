package com.g1_3.cellsure.domain.cycle.dto;

import java.time.OffsetDateTime;

/** 공통 스키마 CycleTarget(ERD cycle_targets): 회차의 제출 대상 원장 */
public record CycleTargetResponse(
        Long cycleTargetId,
        Long collectionCycleId,
        Long ledgerId,
        OffsetDateTime cycleTargetRequestedAt) {
}
