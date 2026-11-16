package com.g1_3.cellsure.domain.gap.dto;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;

/** API-GP-02 응답. 차기 기준은 회차 기준보다 새 개정이 없으면 null이다. */
public record PolicyView(CycleResponse currentCycle, GapPolicyResponse currentPolicy,
        GapPolicyResponse plannedPolicy) {
}
