package com.g1_3.cellsure.domain.version.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/**
 * 같은 조직 + 양식 + 경영계획 연도의 제출 파일 묶음(ERD ledgers).
 * 현재 반영 승인 포인터는 승인·철회 때 바뀌고 @Version으로 동시 수정을 막는다.
 */
@Entity
@Table(name = "ledgers")
public class Ledger {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "ledger_id")
    private Long id;

    @Column(name = "organization_id", nullable = false, updatable = false)
    private Long organizationId;

    @Column(name = "template_id", nullable = false, updatable = false)
    private Long templateId;

    @Column(name = "ledger_planning_year", nullable = false, updatable = false)
    private int planningYear;

    /** 연초 계획 기준 승인 */
    @Column(name = "plan_review_event_id")
    private Long planReviewEventId;

    /** 현재 집계에 반영 중인 승인 */
    @Column(name = "current_review_event_id")
    private Long currentReviewEventId;

    @Column(name = "ledger_name", nullable = false)
    private String name;

    @Column(name = "ledger_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "ledger_row_version", nullable = false)
    private int rowVersion;

    protected Ledger() {
    }

    /**
     * 연초 계획 기준선이 아직 없으면 이 승인으로 정한다. 선택 절차는 D-14 미결이라 원장의 첫 승인을 잠정 기준선으로 둔다.
     * 한 번 정한 기준선은 바꾸지 않는다(계획 승인 철회도 D-14로 막혀 있다).
     */
    public void fixPlanApprovalIfAbsent(Long reviewEventId, OffsetDateTime now) {
        if (planReviewEventId == null) {
            planReviewEventId = reviewEventId;
            updatedAt = now;
        }
    }

    public void changeCurrentApproval(Long reviewEventId, OffsetDateTime now) {
        currentReviewEventId = reviewEventId;
        updatedAt = now;
    }

    public Long getId() {
        return id;
    }

    public Long getOrganizationId() {
        return organizationId;
    }

    public Long getTemplateId() {
        return templateId;
    }

    public int getPlanningYear() {
        return planningYear;
    }

    public Long getPlanReviewEventId() {
        return planReviewEventId;
    }

    public Long getCurrentReviewEventId() {
        return currentReviewEventId;
    }

    public String getName() {
        return name;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
