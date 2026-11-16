package com.g1_3.cellsure.domain.gap.dto;

/** 갭 모아 보기 한 쪽과 다음 커서(마지막 gap_cell_id). 마지막 쪽이면 nextCursor는 null이다. */
public record GapOverviewPage(GapOverviewResponse overview, String nextCursor) {
}
