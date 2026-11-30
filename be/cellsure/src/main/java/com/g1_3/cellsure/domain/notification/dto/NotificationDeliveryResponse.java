package com.g1_3.cellsure.domain.notification.dto;

import java.time.OffsetDateTime;
import java.util.List;

import com.g1_3.cellsure.domain.notification.repository.NotificationRelayRepository.DeliveryRow;

/**
 * AX 알림 중계기가 보낼 알림 한 건(API-NT-04·05, OpenAPI NotificationDelivery).
 * 문구·링크는 중계기가 종류별로 정한다. 금액·증감률은 넣지 않는다.
 * AGENT_PROPOSAL은 agent_proposal_id로 링크(/agent?proposal={id})를 만든다(PingPong 계약 D). 버전이 없으면 조직 이름도 없다.
 */
public record NotificationDeliveryResponse(Long notificationId, String notificationKind, String notificationStatus,
        int notificationAttemptCount, OffsetDateTime notificationScheduledAt, OffsetDateTime notificationSentAt,
        int notificationRowVersion, Long documentVersionId, Long agentProposalId, Long recipientAppUserId,
        String organizationName, Recipient recipient) {

    /** push_tokens: 받는 사람이 앱에 로그인해 등록한 기기(CELL-216). 없으면 빈 목록 */
    public record Recipient(Long appUserId, String email, String displayName, List<String> pushTokens) {
    }

    public static NotificationDeliveryResponse from(DeliveryRow row) {
        return from(row, List.of());
    }

    public static NotificationDeliveryResponse from(DeliveryRow row, List<String> pushTokens) {
        return new NotificationDeliveryResponse(row.notificationId(), row.notificationKind(), row.notificationStatus(),
                row.notificationAttemptCount(), row.notificationScheduledAt(), row.notificationSentAt(),
                row.notificationRowVersion(), row.documentVersionId(), row.agentProposalId(), row.recipientAppUserId(),
                row.organizationName(),
                new Recipient(row.recipientAppUserId(), row.recipientEmail(), row.recipientDisplayName(), pushTokens));
    }
}
