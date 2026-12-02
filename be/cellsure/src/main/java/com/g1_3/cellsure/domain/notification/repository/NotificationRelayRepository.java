package com.g1_3.cellsure.domain.notification.repository;

import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import tools.jackson.databind.JsonNode;

/**
 * AX 알림 중계(CELL-205, API-NT-04·05). 잠금(FOR UPDATE SKIP LOCKED)이 필요해 SQL로 쓴다.
 * SQL은 resources/mapper/notification/NotificationRelayRepository.xml에 있다.
 * 상태를 바꿀 때마다 notification_row_version을 1 올린다(JPA @Version과 같은 칸).
 */
@Mapper
public interface NotificationRelayRepository {

    /**
     * 보낼 차례인 알림을 잠근다. 다른 트랜잭션이 잠근 행은 건너뛰므로 동시에 불러도 서로 다른 알림을 받는다.
     * 대상: PENDING이고 예정 시각이 지난 것, 그리고 SENDING으로 잠근 지 staleBefore보다 오래된 것(중계기 중단 대비).
     */
    List<Long> lockDue(@Param("now") OffsetDateTime now, @Param("staleBefore") OffsetDateTime staleBefore,
            @Param("limit") int limit);

    List<DeliveryRow> findDeliveries(@Param("ids") Collection<Long> ids);

    /** 결과 기록 전에 한 건을 잠근다 */
    Optional<DeliveryRow> findDeliveryForUpdate(@Param("id") long id);

    int markSending(@Param("ids") Collection<Long> ids, @Param("now") OffsetDateTime now);

    int markSent(@Param("id") long id, @Param("providerMessageId") String providerMessageId,
            @Param("now") OffsetDateTime now);

    /** 실패 1회를 센다. retryAt이 있으면 PENDING으로 되돌려 그때 다시 보내고, 없으면 FAILED로 끝낸다. */
    int markFailed(@Param("id") long id, @Param("retryAt") OffsetDateTime retryAt, @Param("now") OffsetDateTime now);

    /** 받는 사람이 비활성이라 보내지 않고 끝낸다(시도 횟수는 세지 않는다) */
    int markUndeliverable(@Param("ids") Collection<Long> ids, @Param("now") OffsetDateTime now);

    /** 실패 사유는 notifications가 아니라 감사 기록에만 남긴다(audit_event_redacted_detail, 11/26 PM) */
    void insertAudit(@Param("action") String action, @Param("notificationId") long notificationId,
            @Param("detail") JsonNode detail, @Param("now") OffsetDateTime now);

    record DeliveryRow(Long notificationId, String notificationKind, String notificationStatus,
            Integer notificationAttemptCount, OffsetDateTime notificationScheduledAt,
            OffsetDateTime notificationSentAt, Integer notificationRowVersion, Long documentVersionId,
            Long agentProposalId, String agentProposalStatus, String organizationName, Long recipientAppUserId, String recipientEmail, String recipientDisplayName,
            Boolean recipientActive) {
    }
}
