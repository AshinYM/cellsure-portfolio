package com.g1_3.cellsure.domain.upload.dto;

import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;

/** API-UP-03 응답 */
public record UploadResponse(DocumentVersionResponse version, ParseRunResponse parseRun) {
}
