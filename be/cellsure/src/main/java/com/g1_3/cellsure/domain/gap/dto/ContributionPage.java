package com.g1_3.cellsure.domain.gap.dto;

/** 기여 세부 한 쪽과 다음 커서(마지막 cell_contribution_id). 마지막 쪽이면 nextCursor는 null이다. */
public record ContributionPage(ContributionDetailsResponse details, String nextCursor) {
}
