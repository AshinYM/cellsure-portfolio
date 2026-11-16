package com.g1_3.cellsure.domain.version.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/**
 * 판단 당시 참고한 소명 개정(ERD review_reasons). 추가만 하고 고치지 않는다.
 * 소명 제출(API-RS-04)이 원문 개정을 연결한다.
 */
@Entity
@Immutable
@Table(name = "review_reasons")
public class ReviewReason {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "review_reason_id")
    private Long id;

    @Column(name = "review_event_id", nullable = false)
    private Long reviewEventId;

    @Column(name = "gap_reason_id", nullable = false)
    private Long gapReasonId;

    /** 조직 원문 개정 */
    @Column(name = "original_reason_revision_id", nullable = false)
    private Long originalReasonRevisionId;

    /** 경영기획 소명 정리본 개정 */
    @Column(name = "planning_reason_revision_id")
    private Long planningReasonRevisionId;

    protected ReviewReason() {
    }

    public static ReviewReason of(Long reviewEventId, Long gapReasonId, Long originalReasonRevisionId,
            Long planningReasonRevisionId) {
        ReviewReason link = new ReviewReason();
        link.reviewEventId = reviewEventId;
        link.gapReasonId = gapReasonId;
        link.originalReasonRevisionId = originalReasonRevisionId;
        link.planningReasonRevisionId = planningReasonRevisionId;
        return link;
    }

    public Long getId() {
        return id;
    }

    public Long getReviewEventId() {
        return reviewEventId;
    }

    public Long getGapReasonId() {
        return gapReasonId;
    }

    public Long getOriginalReasonRevisionId() {
        return originalReasonRevisionId;
    }

    public Long getPlanningReasonRevisionId() {
        return planningReasonRevisionId;
    }
}
