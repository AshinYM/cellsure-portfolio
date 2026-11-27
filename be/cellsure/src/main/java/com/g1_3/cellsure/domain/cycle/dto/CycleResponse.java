package com.g1_3.cellsure.domain.cycle.dto;

import java.time.LocalDate;
import java.time.OffsetDateTime;

/**
 * 공통 스키마 Cycle(ERD collection_cycles). 수집 월은 그달 1일이다.
 * 마감 시각·마감자는 마감된 회차에만 있다(PingPong 계약 B, V4).
 */
public record CycleResponse(
        Long collectionCycleId,
        int collectionCyclePlanningYear,
        LocalDate collectionCycleCollectionMonth,
        Long gapPolicyId,
        OffsetDateTime collectionCycleDueAt,
        String collectionCycleStatus,
        OffsetDateTime collectionCycleClosedAt,
        Long closedByAppUserId,
        OffsetDateTime collectionCycleUpdatedAt,
        int collectionCycleRowVersion) {
}
