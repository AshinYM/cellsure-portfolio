package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

/** API 명세 공통 스키마 ParseRun */
public record ParseRunResponse(
        Long parseRunId,
        Long documentVersionId,
        Long templateRevisionId,
        String parseRunParserVersion,
        String parseRunStatus,
        int parseRunCandidateCellCount,
        int parseRunRecognizedCellCount,
        OffsetDateTime parseRunStartedAt,
        OffsetDateTime parseRunCompletedAt) {
}
