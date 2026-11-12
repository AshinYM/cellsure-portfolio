package com.g1_3.cellsure.domain.gap.dto;

import java.util.List;

import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;

/** API-GP-01 응답. 갭은 두 비교를 모두 담고, 확인 필요 칸(issues)은 갭과 따로 둔다. */
public record GapsResponse(
        DocumentVersionResponse version,
        List<GapComparisonResponse> comparisons,
        List<GapCellResponse> gaps,
        GapPolicyResponse policy,
        List<ParseIssueResponse> issues) {
}
