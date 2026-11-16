package com.g1_3.cellsure.domain.cycle.dto;

import java.time.LocalDate;
import java.time.OffsetDateTime;

/** 공통 스키마 Cycle(ERD collection_cycles). 수집 월은 그달 1일이다. */
public record CycleResponse(
        Long collectionCycleId,
        int collectionCyclePlanningYear,
        LocalDate collectionCycleCollectionMonth,
        Long gapPolicyId,
        OffsetDateTime collectionCycleDueAt,
        String collectionCycleStatus,
        OffsetDateTime collectionCycleUpdatedAt,
        int collectionCycleRowVersion) {
}
