package com.g1_3.cellsure.domain.gap.dto;

import tools.jackson.databind.JsonNode;

/** API 명세 공통 스키마 ParseIssue. 확인 필요 칸(오류 의심군)이며 갭과 구분한다(FR-M2-13). */
public record ParseIssueResponse(
        Long parseIssueId,
        Long currentParseRunId,
        Long versionSheetId,
        String parseIssueSourceRange,
        String parseIssueIssueType,
        String parseIssueSeverity,
        JsonNode parseIssueDetail,
        Long baselineParseRunId) {
}
