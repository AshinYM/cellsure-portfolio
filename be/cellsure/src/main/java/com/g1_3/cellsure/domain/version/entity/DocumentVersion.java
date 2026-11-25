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
import jakarta.persistence.Version;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장에 올라온 파일 하나 = 버전 하나(ERD document_versions, FR-M2-03·04).
 * 계보 두 필드(이전 버전, 비교 기준)는 생성 때 정하고 updatable=false로 고정한다.
 * 바뀌는 값은 업무 상태와 대체 표시뿐이다(4.7.1).
 */
@Entity
@Table(name = "document_versions")
public class DocumentVersion {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "document_version_id")
    private Long id;

    @Column(name = "ledger_id", nullable = false, updatable = false)
    private Long ledgerId;

    @Column(name = "file_asset_id", nullable = false, updatable = false)
    private Long fileAssetId;

    @Column(name = "cycle_target_id", updatable = false)
    private Long cycleTargetId;

    @Column(name = "document_version_version_no", nullable = false, updatable = false)
    private int versionNo;

    /** 업로드 시 고정한 최신 승인 사건. 이후 바꾸지 않는다. */
    @Column(name = "comparison_baseline_review_event_id", updatable = false)
    private Long comparisonBaselineReviewEventId;

    @Column(name = "document_version_upload_comment", nullable = false, updatable = false)
    private String uploadComment;

    @Column(name = "document_version_actual_through_month", updatable = false)
    private Integer actualThroughMonth;

    @Enumerated(EnumType.STRING)
    @Column(name = "document_version_workflow_status")
    private WorkflowStatus workflowStatus;

    /** 작성자(업로더) */
    @Column(name = "app_user_id", nullable = false, updatable = false)
    private Long appUserId;

    @Column(name = "document_version_created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    /** 같은 원장에 바로 앞서 올라온 버전(반려본 포함) */
    @Column(name = "previous_document_version_id", updatable = false)
    private Long previousDocumentVersionId;

    @Column(name = "superseded_by_document_version_id")
    private Long supersededByDocumentVersionId;

    @Column(name = "plan_baseline_review_event_id")
    private Long planBaselineReviewEventId;

    @Column(name = "document_version_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "document_version_row_version", nullable = false)
    private int rowVersion;

    protected DocumentVersion() {
    }

    public static DocumentVersion create(Long ledgerId, Long fileAssetId, Long cycleTargetId, int versionNo,
            Long previousDocumentVersionId, Long comparisonBaselineReviewEventId, String uploadComment,
            Integer actualThroughMonth, WorkflowStatus workflowStatus, Long appUserId, OffsetDateTime now) {
        DocumentVersion version = new DocumentVersion();
        version.workflowStatus = workflowStatus;
        version.ledgerId = ledgerId;
        version.fileAssetId = fileAssetId;
        version.cycleTargetId = cycleTargetId;
        version.versionNo = versionNo;
        version.previousDocumentVersionId = previousDocumentVersionId;
        version.comparisonBaselineReviewEventId = comparisonBaselineReviewEventId;
        version.uploadComment = uploadComment;
        version.actualThroughMonth = actualThroughMonth;
        version.appUserId = appUserId;
        version.createdAt = now;
        version.updatedAt = now;
        // JPA로 INSERT하면 DB 기본값(1) 대신 필드 값이 들어가므로 명세대로 1부터 시작한다.
        version.rowVersion = 1;
        return version;
    }

    public boolean isPendingReview() {
        return workflowStatus == WorkflowStatus.PENDING_REVIEW;
    }

    /*
     * 상태를 바꾸는 메서드는 모두 transition을 거쳐 판단 사건을 함께 만든다(FR-M3-16, NFR-09).
     * 돌려받은 사건은 호출한 서비스가 같은 트랜잭션에서 저장한다.
     */

    /** 파일 전체 승인 = 기준 버전 지정(FR-M3-12). */
    public ReviewEvent approve(Long parseRunId, Long previousApprovalReviewEventId, Long actorId,
            OffsetDateTime now) {
        return transition(ReviewAction.APPROVE, ReviewAction.APPROVE.to(), parseRunId, previousApprovalReviewEventId,
                null, null, actorId, now);
    }

    /** 소명 제출·검토 요청(FR-M3-03). 검토 대기를 유지하고 제출 사건만 남긴다. 반려본이면 검토 대기로 되돌린다. */
    public ReviewEvent submit(Long parseRunId, Long actorId, OffsetDateTime now) {
        return transition(ReviewAction.SUBMIT, ReviewAction.SUBMIT.to(), parseRunId, null, null, null, actorId, now);
    }

    /** 반려. 사유가 필수다(FR-M3-13). */
    public ReviewEvent reject(Long parseRunId, String reason, Long actorId, OffsetDateTime now) {
        if (reason == null || reason.isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "반려 사유를 입력해 주세요.");
        }
        return transition(ReviewAction.REJECT, ReviewAction.REJECT.to(), parseRunId, null, null, reason, actorId,
                now);
    }

    /** 승인 철회. 철회 대상 승인 바로 이전 상태로 되돌린다(FR-M3-15). */
    public ReviewEvent revoke(ReviewEvent approval, String reason, Long actorId, OffsetDateTime now) {
        if (approval.getAction() != ReviewAction.APPROVE || !approval.getDocumentVersionId().equals(id)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전의 승인 사건이 아닙니다.");
        }
        return transition(ReviewAction.REVOKE, approval.getFromStatus(), approval.getParseRunId(), null,
                approval.getId(), reason, actorId, now);
    }

    /** 같은 원장에 새 파일이 오면 검토 대기본은 큐에서 빠지고 버전으로만 남는다(FR-M3-20). */
    public ReviewEvent supersede(Long newDocumentVersionId, Long actorId, OffsetDateTime now) {
        ReviewEvent event = transition(ReviewAction.SUPERSEDE, ReviewAction.SUPERSEDE.to(), null, null, null, null,
                actorId, now);
        supersededByDocumentVersionId = newDocumentVersionId;
        return event;
    }

    /**
     * 계획 대비 갭에 쓴 연초 계획 승인을 처음 계산할 때 고정한다. 이후 원장의 계획 승인이 바뀌어도
     * 이 버전의 계획 대비 갭은 같은 기준으로 재현된다.
     */
    public void fixPlanBaseline(Long planReviewEventId, OffsetDateTime now) {
        if (planBaselineReviewEventId == null && planReviewEventId != null) {
            planBaselineReviewEventId = planReviewEventId;
            updatedAt = now;
        }
    }

    private ReviewEvent transition(ReviewAction action, WorkflowStatus to, Long parseRunId,
            Long previousApprovalReviewEventId, Long revokedReviewEventId, String comment, Long actorId,
            OffsetDateTime now) {
        if (!action.allowsFrom(workflowStatus)) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "현재 상태(" + workflowStatus + ")에서는 " + action + " 할 수 없습니다.");
        }
        ReviewEvent event = ReviewEvent.record(id, parseRunId, action, workflowStatus, to,
                previousApprovalReviewEventId, revokedReviewEventId, comment, actorId, now);
        workflowStatus = to;
        updatedAt = now;
        return event;
    }

    public Long getId() {
        return id;
    }

    public Long getLedgerId() {
        return ledgerId;
    }

    public Long getFileAssetId() {
        return fileAssetId;
    }

    public Long getCycleTargetId() {
        return cycleTargetId;
    }

    public int getVersionNo() {
        return versionNo;
    }

    public Long getComparisonBaselineReviewEventId() {
        return comparisonBaselineReviewEventId;
    }

    public String getUploadComment() {
        return uploadComment;
    }

    public Integer getActualThroughMonth() {
        return actualThroughMonth;
    }

    public WorkflowStatus getWorkflowStatus() {
        return workflowStatus;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }

    public Long getPreviousDocumentVersionId() {
        return previousDocumentVersionId;
    }

    public Long getSupersededByDocumentVersionId() {
        return supersededByDocumentVersionId;
    }

    public Long getPlanBaselineReviewEventId() {
        return planBaselineReviewEventId;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
