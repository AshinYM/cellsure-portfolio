package com.g1_3.cellsure.domain.version.dto;

/** API-RV-02 요청. 화면이 읽은 row_version이 현재 값과 다르면 CONFLICT(409)다. */
public record ApprovalRequest(Long parseRunId, Integer documentVersionRowVersion) {
}
