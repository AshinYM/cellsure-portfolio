package com.g1_3.cellsure.domain.version.entity;

/** review_events 사건 종류. ERD 설계 코드이며 확정 enum은 D-04 미결이다. */
public enum ReviewAction {
    SUBMIT,
    APPROVE,
    REJECT,
    REVOKE,
    SUPERSEDE
}
