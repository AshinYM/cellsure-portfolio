package com.g1_3.cellsure.domain.version.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/**
 * 판단 당시 참고한 소명 개정(ERD review_reasons). 판단 이력 조회용으로 읽기만 한다.
 * 연결 생성은 소명·검토 작업(4.7.3·4.7.4, MVP-2)이 맡는다.
 */
@Entity
@Immutable
@Table(name = "review_reasons")
public class ReviewReason {

    @Id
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
