package com.g1_3.cellsure.domain.cycle.dto;

import java.util.List;

import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.notification.dto.NotificationResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;

/**
 * API-SY-02 목록 항목(공통 스키마 Submission). 버전·판단 사건·알림은 이 제출 대상에 귀속된 버전 전체,
 * 소명·갭은 최신 버전(현재 제출본) 것이다.
 */
public record SubmissionResponse(
        CycleTargetResponse target,
        LedgerResponse ledger,
        List<DocumentVersionResponse> versions,
        List<ReviewEventResponse> reviewEvents,
        List<ReasonView> reasons,
        List<GapCellResponse> gaps,
        List<NotificationResponse> notifications) {

    public SubmissionResponse {
        versions = List.copyOf(versions);
        reviewEvents = List.copyOf(reviewEvents);
        reasons = List.copyOf(reasons);
        gaps = List.copyOf(gaps);
        notifications = List.copyOf(notifications);
    }
}
