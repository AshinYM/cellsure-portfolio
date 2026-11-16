package com.g1_3.cellsure.domain.version.entity;

/**
 * 첨부1 버전의 업무 상태(FR-M3-17). 최소 네 구분만 확정이고 정식 코드·전이는 D-04 미결이다.
 * 코드가 확정되면 이 enum 이름만 바꾼다. 첨부2·3(PARSE_ONLY)은 상태 없이 NULL이다.
 */
public enum WorkflowStatus {
    PENDING_REVIEW,
    APPROVED,
    REJECTED,
    SUPERSEDED
}
