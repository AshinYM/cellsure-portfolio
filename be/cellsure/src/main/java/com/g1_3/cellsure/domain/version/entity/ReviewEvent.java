package com.g1_3.cellsure.domain.version.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/**
 * 버전 상태 변화 사건(ERD review_events). 추가만 하는 테이블이다.
 * 상태 변화는 사건 행으로 남기고 고치거나 지우지 않는다(API 명세 1.4).
 */
@Entity
@Immutable
@Table(name = "review_events")
public class ReviewEvent {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "review_event_id")
    private Long id;

    @Column(name = "document_version_id", nullable = false)
    private Long documentVersionId;

    @Column(name = "parse_run_id")
    private Long parseRunId;

    @Enumerated(EnumType.STRING)
    @Column(name = "review_event_action", nullable = false)
    private ReviewAction action;

    @Enumerated(EnumType.STRING)
    @Column(name = "review_event_from_status", nullable = false)
    private WorkflowStatus fromStatus;

    @Enumerated(EnumType.STRING)
    @Column(name = "review_event_to_status", nullable = false)
    private WorkflowStatus toStatus;

    @Column(name = "previous_approval_review_event_id")
    private Long previousApprovalReviewEventId;

    @Column(name = "revoked_review_event_id")
    private Long revokedReviewEventId;

    @Column(name = "review_event_review_comment")
    private String reviewComment;

    /** 판단자 */
    @Column(name = "app_user_id", nullable = false)
    private Long appUserId;

    @Column(name = "review_event_acted_at", nullable = false)
    private OffsetDateTime actedAt;

    protected ReviewEvent() {
    }

    public static ReviewEvent approve(DocumentVersion version, Long parseRunId, Long previousApprovalReviewEventId,
            Long actorId, OffsetDateTime now) {
        return create(version.getId(), parseRunId, ReviewAction.APPROVE, version.getWorkflowStatus(),
                WorkflowStatus.APPROVED, previousApprovalReviewEventId, actorId, now);
    }

    /** 대체 사건은 판단할 수치 실행이 없어 parse_run_id가 NULL이다. */
    public static ReviewEvent supersede(DocumentVersion version, Long actorId, OffsetDateTime now) {
        return create(version.getId(), null, ReviewAction.SUPERSEDE, version.getWorkflowStatus(),
                WorkflowStatus.SUPERSEDED, null, actorId, now);
    }

    private static ReviewEvent create(Long documentVersionId, Long parseRunId, ReviewAction action,
            WorkflowStatus fromStatus, WorkflowStatus toStatus, Long previousApprovalReviewEventId, Long actorId,
            OffsetDateTime now) {
        ReviewEvent event = new ReviewEvent();
        event.documentVersionId = documentVersionId;
        event.parseRunId = parseRunId;
        event.action = action;
        event.fromStatus = fromStatus;
        event.toStatus = toStatus;
        event.previousApprovalReviewEventId = previousApprovalReviewEventId;
        event.appUserId = actorId;
        event.actedAt = now;
        return event;
    }

    public Long getId() {
        return id;
    }

    public Long getDocumentVersionId() {
        return documentVersionId;
    }

    public Long getParseRunId() {
        return parseRunId;
    }

    public ReviewAction getAction() {
        return action;
    }

    public WorkflowStatus getFromStatus() {
        return fromStatus;
    }

    public WorkflowStatus getToStatus() {
        return toStatus;
    }

    public Long getPreviousApprovalReviewEventId() {
        return previousApprovalReviewEventId;
    }

    public Long getRevokedReviewEventId() {
        return revokedReviewEventId;
    }

    public String getReviewComment() {
        return reviewComment;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public OffsetDateTime getActedAt() {
        return actedAt;
    }
}
