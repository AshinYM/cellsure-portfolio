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

    /** 사건은 DocumentVersion의 상태 전이에서만 만든다. 상태만 바뀌고 이력이 빠지는 일을 막는다. */
    static ReviewEvent record(Long documentVersionId, Long parseRunId, ReviewAction action,
            WorkflowStatus fromStatus, WorkflowStatus toStatus, Long previousApprovalReviewEventId,
            Long revokedReviewEventId, String reviewComment, Long actorId, OffsetDateTime now) {
        ReviewEvent event = new ReviewEvent();
        event.documentVersionId = documentVersionId;
        event.parseRunId = parseRunId;
        event.action = action;
        event.fromStatus = fromStatus;
        event.toStatus = toStatus;
        event.previousApprovalReviewEventId = previousApprovalReviewEventId;
        event.revokedReviewEventId = revokedReviewEventId;
        event.reviewComment = reviewComment;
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
