package com.g1_3.cellsure.domain.upload.dto;

import java.math.BigDecimal;
import java.util.List;

import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;

/** API-UP-04 응답. recognition_rate는 후보 칸이 없으면 null이다(분모 TBD(D-08)). */
public record RecognitionResponse(ParseRunResponse parseRun, DocumentVersionResponse version,
        Long templateRevisionId, BigDecimal recognitionRate, List<ParseIssueResponse> issues) {

    public RecognitionResponse {
        issues = List.copyOf(issues);
    }
}
