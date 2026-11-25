package com.g1_3.cellsure.domain.version.entity;

import java.util.EnumSet;
import java.util.Set;

/**
 * review_events 사건 종류와 허용 전이(WBS 4.7.2). ERD 설계 코드이며 확정 enum·전이는 D-04 미결이다.
 * 기획서로 확정된 전이만 둔다.
 * - 승인·반려·대체: 검토 대기에서만(FR-M3-12·13, FR-M3-20)
 * - 철회: 승인에서 승인 바로 이전 상태로(FR-M3-15). 도착 상태는 철회 대상 승인 사건이 정한다
 * - 소명 제출: 검토 대기에서 검토 대기로. 상태를 바꾸는 시점(D-04)이 미결이라 사건과 참고 소명만 남긴다
 * - 검토 재요청: 반려에서 검토 대기로. 같은 버전이 다시 검토 큐에 들어간다(CELL-177, 최신 반려본만은 서비스가 확인)
 */
public enum ReviewAction {
    SUBMIT(EnumSet.of(WorkflowStatus.PENDING_REVIEW, WorkflowStatus.REJECTED), WorkflowStatus.PENDING_REVIEW),
    APPROVE(EnumSet.of(WorkflowStatus.PENDING_REVIEW), WorkflowStatus.APPROVED),
    REJECT(EnumSet.of(WorkflowStatus.PENDING_REVIEW), WorkflowStatus.REJECTED),
    REVOKE(EnumSet.of(WorkflowStatus.APPROVED), null),
    SUPERSEDE(EnumSet.of(WorkflowStatus.PENDING_REVIEW), WorkflowStatus.SUPERSEDED);

    private final Set<WorkflowStatus> allowedFrom;
    private final WorkflowStatus to;

    ReviewAction(Set<WorkflowStatus> allowedFrom, WorkflowStatus to) {
        this.allowedFrom = allowedFrom;
        this.to = to;
    }

    public boolean allowsFrom(WorkflowStatus status) {
        return status != null && allowedFrom.contains(status);
    }

    /** 고정된 도착 상태. 철회처럼 사건마다 다르면 null이다. */
    WorkflowStatus to() {
        return to;
    }
}
