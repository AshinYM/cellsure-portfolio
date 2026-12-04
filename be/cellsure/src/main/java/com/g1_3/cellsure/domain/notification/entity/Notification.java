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

    /** 알림 대상 버전. 회차·기획 제안 알림은 없을 수 있다(V4) */
    @Column(name = "document_version_id", updatable = false)
    private Long documentVersionId;

    /** 수신자(조직 책임 정 또는 부). 경영기획 수신이면 없다(V4) */
    @Column(name = "organization_member_id", updatable = false)
    private Long organizationMemberId;

    /** 받는 사용자. 조직 배정 없이 받는 경영기획 알림에 쓴다(V4, PingPong 계약 D) */
    @Column(name = "recipient_app_user_id", updatable = false)
    private Long recipientAppUserId;

    /** 알림 원인 Agent 제안(AGENT_PROPOSAL) */
    @Column(name = "agent_proposal_id", updatable = false)
    private Long agentProposalId;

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

    /**
     * 검토 요청 도착 알림(12/4). 경영기획에게 직접 보내므로 조직 배정은 없고, 보낸 사람은 검토를 요청한 조직 담당자다.
     */
    public static Notification requestReviewRequested(Long documentVersionId, Long reviewEventId, Long senderId,
            Long recipientAppUserId, String idempotencyKey, OffsetDateTime now) {
        Notification notification = request(documentVersionId, null, NotificationKind.REVIEW_REQUESTED,
                idempotencyKey, senderId, reviewEventId, null, now);
        notification.recipientAppUserId = recipientAppUserId;
        return notification;
    }

    /**
     * Agent 제안 알림(PingPong 계약 D). 부서 제안은 조직 배정(organizationMemberId)과 사용자를 함께,
     * 기획 제안은 사용자만 둔다. 자동 요청이라 발송자(app_user_id)는 없다.
     */
    public static Notification requestAgentProposal(Long agentProposalId, Long documentVersionId,
            Long organizationMemberId, Long recipientAppUserId, String idempotencyKey, OffsetDateTime now) {
        Notification notification = request(documentVersionId, organizationMemberId, NotificationKind.AGENT_PROPOSAL,
                idempotencyKey, null, null, null, now);
        notification.recipientAppUserId = recipientAppUserId;
        notification.agentProposalId = agentProposalId;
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
