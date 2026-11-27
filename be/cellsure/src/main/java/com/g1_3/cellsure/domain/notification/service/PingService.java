package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 경영기획의 수동 Ping(API-NT-01, FR-M3-02). 자동 Ping과 같은 키를 써서, 이미 받은 사람에게는 다시 보내지 않는다.
 * 기준 미만 수동 Ping(D-10)과 경영기획이 직접 올린 파일(D-20)은 미결이라 DECISION_REQUIRED로 거부한다.
 */
@Service
public class PingService {

    static final String FULL_REVIEW = "FULL_REVIEW";

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;
    private final PingQueryRepository pingQueryRepository;
    private final NotificationService notificationService;
    private final UserQueryService userQueryService;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public PingService(DocumentVersionRepository documentVersionRepository, LedgerRepository ledgerRepository,
            PingQueryRepository pingQueryRepository, NotificationService notificationService,
            UserQueryService userQueryService, Clock clock, CycleLockGuard cycleLockGuard) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
        this.pingQueryRepository = pingQueryRepository;
        this.notificationService = notificationService;
        this.userQueryService = userQueryService;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    @Transactional
    public Requested ping(Long documentVersionId, long actorId) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        Ledger ledger = ledgerRepository.findByIdForUpdate(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));

        if (!FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledgerId))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "Ping은 첨부1에만 보냅니다.");
        }
        if (version.getAppUserId().equals(actorId)) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "자기가 올린 파일의 Ping 처리는 정해지지 않았습니다(D-20).");
        }
        if (!pingQueryRepository.hasExceedingGap(documentVersionId)) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED, "기준을 넘은 갭이 없는 수동 Ping은 정해지지 않았습니다(D-10).");
        }

        Requested requested = notificationService.request(
                new NotificationTarget(documentVersionId, ledger.getOrganizationId()), NotificationKind.PING,
                actorId, null, null, OffsetDateTime.now(clock));
        if (requested.notifications().isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "Ping을 받을 책임 정·부가 없습니다.");
        }
        return requested;
    }
}
