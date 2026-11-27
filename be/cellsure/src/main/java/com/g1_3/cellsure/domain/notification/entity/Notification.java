package com.g1_3.cellsure.domain.notification.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/**
 * Ping·리마인드·반려 알림의 발송 요청 기록(ERD notifications, FR-M8-04).
 * 여기서는 요청(PENDING)만 남긴다. 실제 전달은 AX 알림 중계기가 API-NT-04·05로 가져가 사내 알림 MCP로 보내고
 * 상태를 바꾼다(CELL-205, 11/26 PM 결정. Gmail은 쓰지 않는다).
 */
@Entity
@Table(name = "notifications")
public class Notification {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "notification_id")
    private Long id;

    @Column(name = "document_version_id", nullable = false, updatable = false)
    private Long documentVersionId;

    /** 수신자(조직 책임 정 또는 부) */
    @Column(name = "organization_member_id", nullable = false, updatable = false)
    private Long organizationMemberId;

    /** 반려 등 원인 사건 */
    @Column(name = "review_event_id", updatable = false)
    private Long reviewEventId;

    /** 수동 발송자. 시스템이면 NULL */
    @Column(name = "app_user_id", updatable = false)
    private Long appUserId;

    @Enumerated(EnumType.STRING)
    @Column(name = "notification_kind", nullable = false, updatable = false)
    private NotificationKind kind;

    @Column(name = "notification_idempotency_key", nullable = false, updatable = false)
    private String idempotencyKey;

    @Enumerated(EnumType.STRING)
    @Column(name = "notification_status", nullable = false)
    private NotificationStatus status;

    @Column(name = "notification_attempt_count", nullable = false)
    private int attemptCount;

    @Column(name = "notification_scheduled_at", nullable = false)
    private OffsetDateTime scheduledAt;

    @Column(name = "notification_sent_at")
    private OffsetDateTime sentAt;

    @Column(name = "notification_provider_message_id")
    private String providerMessageId;

    /** 알림 원인 갭 비교. 묶음 발송 방식은 미결이다 */
    @Column(name = "gap_comparison_id", updatable = false)
    private Long gapComparisonId;

    @Column(name = "notification_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "notification_row_version", nullable = false)
    private int rowVersion;

    protected Notification() {
    }

    public static Notification request(Long documentVersionId, Long organizationMemberId, NotificationKind kind,
            String idempotencyKey, Long appUserId, Long reviewEventId, Long gapComparisonId, OffsetDateTime now) {
        Notification notification = new Notification();
        notification.documentVersionId = documentVersionId;
        notification.organizationMemberId = organizationMemberId;
        notification.kind = kind;
        notification.idempotencyKey = idempotencyKey;
        notification.appUserId = appUserId;
        notification.reviewEventId = reviewEventId;
        notification.gapComparisonId = gapComparisonId;
        notification.status = NotificationStatus.PENDING;
        notification.scheduledAt = now;
        notification.updatedAt = now;
        // JPA INSERT는 DB 기본값 대신 필드 값을 넣으므로 명세대로 1부터 시작한다.
        notification.rowVersion = 1;
        return notification;
    }

    public Long getId() {
        return id;
    }

    public Long getDocumentVersionId() {
        return documentVersionId;
    }

    public Long getOrganizationMemberId() {
        return organizationMemberId;
    }

    public Long getReviewEventId() {
        return reviewEventId;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public NotificationKind getKind() {
        return kind;
    }

    public String getIdempotencyKey() {
        return idempotencyKey;
    }

    public NotificationStatus getStatus() {
        return status;
    }

    public int getAttemptCount() {
        return attemptCount;
    }

    public OffsetDateTime getScheduledAt() {
        return scheduledAt;
    }

    public OffsetDateTime getSentAt() {
        return sentAt;
    }

    public String getProviderMessageId() {
        return providerMessageId;
    }

    public Long getGapComparisonId() {
        return gapComparisonId;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
