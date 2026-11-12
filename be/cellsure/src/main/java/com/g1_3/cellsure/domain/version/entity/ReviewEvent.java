package com.g1_3.cellsure.domain.version.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/**
 * 버전 상태 변화 사건(ERD review_events). 추가만 하는 테이블이다.
 * 사건 생성은 승인·반려·철회 작업(4.7.x)이 맡고, 여기서는 계보 조회용으로 읽기만 한다.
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

    /** SUBMIT, APPROVE, REJECT, REVOKE, SUPERSEDE (설계 코드, D-04 미결) */
    @Column(name = "review_event_action", nullable = false)
    private String action;

    @Column(name = "review_event_from_status", nullable = false)
    private String fromStatus;

    @Column(name = "review_event_to_status", nullable = false)
    private String toStatus;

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

    public Long getId() {
        return id;
    }

    public Long getDocumentVersionId() {
        return documentVersionId;
    }

    public Long getParseRunId() {
        return parseRunId;
    }

    public String getAction() {
        return action;
    }

    public String getFromStatus() {
        return fromStatus;
    }

    public String getToStatus() {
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
