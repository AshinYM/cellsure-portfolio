package com.g1_3.cellsure.domain.version.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Optional;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.NewDocumentVersion;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장에 새 버전을 덮어쓰기 없이 추가하고 계보 두 필드를 고정한다(FR-M2-03·04, WBS 4.2.1).
 * - 이전 버전: 같은 원장에 바로 앞서 올라온 버전(반려본 포함)
 * - 비교 기준: 동일 원장의 직전 달 마감본(없으면 null). 같은 달 정정본은 비교 기준이 아니다.
 * 첨부1이면 새 버전은 검토 대기로 들어가고, 앞 검토 대기본은 대체됨으로 큐에서 빠진다(FR-M3-20, WBS 4.7.1).
 * 승인된 제출 대상에는 승인을 철회하기 전까지 새 버전을 받지 않는다(12/3 PM). 철회하면 그 버전은 검토 대기로 돌아간다.
 */
@Service
public class DocumentVersionService {

    static final String FULL_REVIEW = "FULL_REVIEW";

    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final Clock clock;

    public DocumentVersionService(LedgerRepository ledgerRepository,
            DocumentVersionRepository documentVersionRepository, ReviewEventRepository reviewEventRepository,
            Clock clock) {
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.clock = clock;
    }

    @Transactional
    public DocumentVersion create(NewDocumentVersion request) {
        Ledger ledger = ledgerRepository.findByIdForUpdate(request.ledgerId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!ledger.getTemplateId().equals(request.templateId())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "선택한 양식이 원장의 양식과 다릅니다.");
        }
        boolean fullReview = FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledger.getId()));
        if (fullReview && request.cycleTargetId() != null && documentVersionRepository
                .existsByCycleTargetIdAndWorkflowStatus(request.cycleTargetId(), WorkflowStatus.APPROVED)) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "이미 승인된 제출 대상입니다. 고칠 내용이 있으면 승인을 철회한 뒤 다시 올리세요.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);

        // 원장 행을 잠근 뒤 읽으므로 같은 원장에 동시에 올라와도 번호와 이전 버전이 겹치지 않는다.
        Optional<DocumentVersion> latest = documentVersionRepository
                .findTopByLedgerIdOrderByVersionNoDesc(ledger.getId());

        DocumentVersion version = documentVersionRepository.save(DocumentVersion.create(
                ledger.getId(),
                request.fileAssetId(),
                request.cycleTargetId(),
                latest.map(v -> v.getVersionNo() + 1).orElse(1),
                latest.map(DocumentVersion::getId).orElse(null),
                fullReview ? comparisonBaseline(ledger.getId(), request.cycleTargetId()) : null,
                request.uploadComment() == null ? "" : request.uploadComment(),
                request.actualThroughMonth(),
                fullReview ? WorkflowStatus.PENDING_REVIEW : null,
                request.uploaderId(),
                now));

        // 첨부2·3은 업무 사건을 만들지 않는다(API-UP-03).
        if (fullReview) {
            supersedePendingVersions(ledger.getId(), version, request.uploaderId(), now);
        }
        return version;
    }

    private Long comparisonBaseline(Long ledgerId, Long cycleTargetId) {
        return cycleTargetId == null ? null
                : reviewEventRepository.findPreviousMonthFinalApproval(ledgerId, cycleTargetId).orElse(null);
    }

    private void supersedePendingVersions(Long ledgerId, DocumentVersion newVersion, Long actorId,
            OffsetDateTime now) {
        for (DocumentVersion pending : documentVersionRepository.findByLedgerIdAndWorkflowStatus(ledgerId,
                WorkflowStatus.PENDING_REVIEW)) {
            if (pending.getId().equals(newVersion.getId())) {
                continue;
            }
            reviewEventRepository.save(pending.supersede(newVersion.getId(), actorId, now));
        }
    }
}
