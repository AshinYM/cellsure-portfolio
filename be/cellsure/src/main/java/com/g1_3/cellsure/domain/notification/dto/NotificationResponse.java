package com.g1_3.cellsure.domain.notification.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.entity.NotificationStatus;

/** API 명세 공통 스키마 Notification. 중복 방지 키와 메일 서비스 메시지 ID는 내보내지 않는다. */
public record NotificationResponse(
        Long notificationId,
        Long documentVersionId,
        Long organizationMemberId,
        Long reviewEventId,
        Long appUserId,
        NotificationKind notificationKind,
        NotificationStatus notificationStatus,
        int notificationAttemptCount,
        OffsetDateTime notificationScheduledAt,
        OffsetDateTime notificationSentAt,
        Long gapComparisonId,
        OffsetDateTime notificationUpdatedAt,
        int notificationRowVersion) {

    public static NotificationResponse from(Notification notification) {
        return new NotificationResponse(
                notification.getId(),
                notification.getDocumentVersionId(),
                notification.getOrganizationMemberId(),
                notification.getReviewEventId(),
                notification.getAppUserId(),
                notification.getKind(),
                notification.getStatus(),
                notification.getAttemptCount(),
                notification.getScheduledAt(),
                notification.getSentAt(),
                notification.getGapComparisonId(),
                notification.getUpdatedAt(),
                notification.getRowVersion());
    }
}
