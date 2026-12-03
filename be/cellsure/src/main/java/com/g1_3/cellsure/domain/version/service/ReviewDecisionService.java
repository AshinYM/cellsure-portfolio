package com.g1_3.cellsure.domain.version.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 경영기획의 파일 전체 판단: 승인(API-RV-02), 반려(API-RV-03), 승인 철회(API-RV-04).
 * 판단 사건 추가와 원장의 현재 반영 승인 변경을 원장 행을 잠근 한 트랜잭션에서 처리한다.
 * 재제출은 업로드가 새 버전으로 만든다(FR-M2-05).
 */
@Service
public class ReviewDecisionService {

    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_APPROVED = "VERSION_APPROVED";
    static final String AUDIT_REJECTED = "VERSION_REJECTED";
    static final String AUDIT_REVOKED = "APPROVAL_REVOKED";
    static final String AUDIT_TARGET_TYPE = "DOCUMENT_VERSION";

    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final UserQueryService userQueryService;
    private final AuditEventRepository auditEventRepository;
    private final NotificationService notificationService;
    private final ReviewStages reviewStages;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;
    private final LedgerLocks ledgerLocks;
    private final CycleCloseService cycleCloseService;

    public ReviewDecisionService(LedgerRepository ledgerRepository,
            DocumentVersionRepository documentVersionRepository, ReviewEventRepository reviewEventRepository,
            UserQueryService userQueryService, AuditEventRepository auditEventRepository,
            NotificationService notificationService, ReviewStages reviewStages, Clock clock,
            CycleLockGuard cycleLockGuard, LedgerLocks ledgerLocks, CycleCloseService cycleCloseService) {
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.userQueryService = userQueryService;
        this.auditEventRepository = auditEventRepository;
        this.notificationService = notificationService;
        this.reviewStages = reviewStages;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
        this.ledgerLocks = ledgerLocks;
        this.cycleCloseService = cycleCloseService;
    }

    @Transactional
    public ReviewDecisionResponse approve(Long documentVersionId, Long parseRunId, int requestedRowVersion,
            Long actorId) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        cycleLockGuard.requireEarlierClosedForVersion(documentVersionId);
        Ledger ledger = lockLedgerOf(documentVersionId);
        DocumentVersion version = readPendingForReview(documentVersionId, parseRunId, requestedRowVersion, actorId,
                "승인");

        OffsetDateTime now = OffsetDateTime.now(clock);
        ReviewEvent event = reviewEventRepository.save(
                version.approve(parseRunId, ledger.getCurrentReviewEventId(), actorId, now));
        ledger.changeCurrentApproval(event.getId(), now);
        ledger.fixPlanApprovalIfAbsent(event.getId(), now);
        ReviewDecisionResponse response = finish(AUDIT_APPROVED, event, version, ledger, actorId, now);
        if (version.getCycleTargetId() == null) {
            cycleCloseService.openFirstMonthIfBaselinesApproved(actorId, ledger.getPlanningYear(), now);
        }
        return response;
    }

    /** 반려해도 원장의 현재 반영 승인은 그대로다. 조직 책임 정·부에게 반려 알림을 요청한다(FR-M3-13). */
    @Transactional
    public ReviewDecisionResponse reject(Long documentVersionId, Long parseRunId, String reason,
            int requestedRowVersion, Long actorId) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        Ledger ledger = lockLedgerOf(documentVersionId);
        DocumentVersion version = readPendingForReview(documentVersionId, parseRunId, requestedRowVersion, actorId,
                "반려");

        OffsetDateTime now = OffsetDateTime.now(clock);
        ReviewEvent event = reviewEventRepository.save(version.reject(parseRunId, reason, actorId, now));
        notificationService.request(new NotificationTarget(version.getId(), ledger.getOrganizationId()),
                NotificationKind.REJECTED, actorId, event.getId(), null, now);
        return finish(AUDIT_REJECTED, event, version, ledger, actorId, now);
    }

    /**
     * 원장의 현재 반영 승인만 철회한다. 버전은 승인 바로 이전 상태로, 원장 포인터는 그 승인 직전의
     * 현재 반영 승인으로 돌아간다(FR-M3-15). 승인 사건은 지우지 않는다.
     * 철회가 후속 버전·옛 승인에 미치는 영향(D-03), 계획 승인(D-14), 자기 제출 철회(D-20)는 미결이라
     * DECISION_REQUIRED로 거부한다.
     */
    @Transactional
    public ReviewDecisionResponse revoke(Long documentVersionId, Long revokedReviewEventId, String reason,
            int requestedRowVersion, Long actorId) {
        userQueryService.requirePlanner(actorId);
        var cycle = cycleCloseService.lockForRevocation(documentVersionId);
        Ledger ledger = lockLedgerOf(documentVersionId);
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        ReviewEvent approval = revocableApproval(version, ledger, revokedReviewEventId, requestedRowVersion, actorId);
        OffsetDateTime now = OffsetDateTime.now(clock);
        ReviewEvent revocation = version.revoke(approval, reason, actorId, now);
        cycle.ifPresent(locked -> cycleCloseService.reopenForRevocation(locked, actorId, reason, now));
        ReviewEvent event = reviewEventRepository.save(revocation);
        ledger.changeCurrentApproval(approval.getPreviousApprovalReviewEventId(), now);
        return finish(AUDIT_REVOKED, event, version, ledger, actorId, now);
    }

    private ReviewEvent revocableApproval(DocumentVersion version, Ledger ledger, Long revokedReviewEventId,
            int requestedRowVersion, Long actorId) {
        if (version.getAppUserId().equals(actorId)) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED, "자기가 올린 파일의 승인 철회는 정해지지 않았습니다(D-20).");
        }
        RowVersions.verify(requestedRowVersion, version.getRowVersion());
        ReviewEvent approval = reviewEventRepository.findById(revokedReviewEventId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (approval.getAction() != ReviewAction.APPROVE || !approval.getDocumentVersionId().equals(version.getId())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전의 승인 사건이 아닙니다.");
        }
        if (reviewEventRepository.existsByRevokedReviewEventId(approval.getId())) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 철회된 승인입니다.");
        }
        if (approval.getId().equals(ledger.getPlanReviewEventId())) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED, "계획 승인의 철회는 정해지지 않았습니다(D-14).");
        }
        if (!approval.getId().equals(ledger.getCurrentReviewEventId())) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "현재 반영 승인이 아닌 옛 승인의 철회는 정해지지 않았습니다(D-03).");
        }
        if (!documentVersionRepository.findByLedgerIdAndWorkflowStatus(ledger.getId(), WorkflowStatus.PENDING_REVIEW)
                .isEmpty()) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "같은 원장에 검토 대기 버전이 있어 철회 영향이 정해지지 않았습니다(D-03).");
        }

        return approval;
    }

    private Ledger lockLedgerOf(Long documentVersionId) {
        return ledgerLocks.lockOfVersion(documentVersionId);
    }

    /** 잠근 뒤에 읽어야 동시에 들어온 업로드의 대체 처리가 반영된 상태를 본다. */
    private DocumentVersion readPendingForReview(Long documentVersionId, Long parseRunId, int requestedRowVersion,
            Long actorId, String decision) {
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (version.getAppUserId().equals(actorId)) {
            throw new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN);
        }
        RowVersions.verify(requestedRowVersion, version.getRowVersion());
        if (!version.isPendingReview()) {
            throw new BusinessException(ErrorCode.CONFLICT, "검토 대기 상태인 버전만 " + decision + "할 수 있습니다.");
        }
        // 소명 전은 조직의 검토 요청을 기다리는 중이라 검토 큐가 아니다(FR-M3-19).
        switch (reviewStages.stageOf(version)) {
            case REASON_PENDING -> throw new BusinessException(ErrorCode.CONFLICT,
                    "소명 전인 버전은 " + decision + "할 수 없습니다. 조직의 검토 요청을 기다려 주세요.");
            case GAPS_NOT_READY -> throw new BusinessException(ErrorCode.CONFLICT,
                    "갭 계산이 끝나지 않은 버전은 " + decision + "할 수 없습니다.");
            case IN_QUEUE -> {
            }
        }
        if (!documentVersionRepository.existsParseRun(documentVersionId, parseRunId)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전의 수치 실행이 아닙니다.");
        }
        return version;
    }

    private ReviewDecisionResponse finish(String auditAction, ReviewEvent event, DocumentVersion version,
            Ledger ledger, Long actorId, OffsetDateTime now) {
        auditEventRepository.save(AuditEvent.record(actorId, auditAction, AUDIT_TARGET_TYPE,
                String.valueOf(version.getId()), now));
        // 응답에 올라간 row_version을 내보내려고 먼저 반영한다.
        ledgerRepository.flush();
        return new ReviewDecisionResponse(ReviewEventResponse.from(event), DocumentVersionResponse.from(version),
                LedgerResponse.from(ledger));
    }
}
