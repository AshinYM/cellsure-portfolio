package com.g1_3.cellsure.domain.version.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.ApprovalResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 파일 전체 승인 = 기준 버전 지정(API-RV-02, FR-M3-12).
 * 승인 사건 추가와 원장의 현재 반영 승인 변경을 원장 행을 잠근 한 트랜잭션에서 처리한다.
 */
@Service
public class ApprovalService {

    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final Clock clock;

    public ApprovalService(LedgerRepository ledgerRepository, DocumentVersionRepository documentVersionRepository,
            ReviewEventRepository reviewEventRepository, Clock clock) {
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.clock = clock;
    }

    @Transactional
    public ApprovalResponse approve(Long documentVersionId, Long parseRunId, int requestedRowVersion,
            Long actorId) {
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        Ledger ledger = ledgerRepository.findByIdForUpdate(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        // 잠근 뒤에 읽어야 동시에 들어온 업로드의 대체 처리가 반영된 상태를 본다.
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));

        if (version.getAppUserId().equals(actorId)) {
            throw new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN);
        }
        RowVersions.verify(requestedRowVersion, version.getRowVersion());
        if (!version.isPendingReview()) {
            throw new BusinessException(ErrorCode.CONFLICT, "검토 대기 상태인 버전만 승인할 수 있습니다.");
        }
        if (!documentVersionRepository.existsParseRun(documentVersionId, parseRunId)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전의 수치 실행이 아닙니다.");
        }

        OffsetDateTime now = OffsetDateTime.now(clock);
        ReviewEvent event = reviewEventRepository.save(
                ReviewEvent.approve(version, parseRunId, ledger.getCurrentReviewEventId(), actorId, now));
        version.approve(now);
        ledger.changeCurrentApproval(event.getId(), now);
        // 응답에 올라간 row_version을 내보내려고 먼저 반영한다.
        ledgerRepository.flush();

        return new ApprovalResponse(ReviewEventResponse.from(event), DocumentVersionResponse.from(version),
                LedgerResponse.from(ledger));
    }
}
