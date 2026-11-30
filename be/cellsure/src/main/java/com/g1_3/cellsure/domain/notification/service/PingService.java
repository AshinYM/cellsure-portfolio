package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.service.LedgerLocks;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 경영기획의 수동 Ping(API-NT-01, FR-M3-02). 자동 Ping과 같은 키를 써서, 이미 받은 사람에게는 다시 보내지 않는다.
 * 자동 Ping과 같은 규칙을 쓴다: 경영기획이 직접 올린 파일에도 조직 책임 정·부에게 보내고(11/30 PM), 처음 기준을 넘은 비교를 남긴다.
 * 기준 미만 수동 Ping(D-10)은 미결이라 DECISION_REQUIRED로 거부한다.
 */
@Service
public class PingService {

    static final String FULL_REVIEW = "FULL_REVIEW";

    private final LedgerRepository ledgerRepository;
    private final PingQueryRepository pingQueryRepository;
    private final NotificationService notificationService;
    private final UserQueryService userQueryService;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;
    private final LedgerLocks ledgerLocks;

    public PingService(LedgerRepository ledgerRepository,
            PingQueryRepository pingQueryRepository, NotificationService notificationService,
            UserQueryService userQueryService, Clock clock, CycleLockGuard cycleLockGuard, LedgerLocks ledgerLocks) {
        this.ledgerRepository = ledgerRepository;
        this.pingQueryRepository = pingQueryRepository;
        this.notificationService = notificationService;
        this.userQueryService = userQueryService;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
        this.ledgerLocks = ledgerLocks;
    }

    @Transactional
    public Requested ping(Long documentVersionId, long actorId) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        Ledger ledger = ledgerLocks.lockOfVersion(documentVersionId);
        Long ledgerId = ledger.getId();

        if (!FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledgerId))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "Ping은 첨부1에만 보냅니다.");
        }
        Long exceedingComparisonId = pingQueryRepository.findFirstExceedingComparisonId(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.DECISION_REQUIRED,
                        "기준을 넘은 갭이 없는 수동 Ping은 정해지지 않았습니다(D-10)."));

        Requested requested = notificationService.request(
                new NotificationTarget(documentVersionId, ledger.getOrganizationId()), NotificationKind.PING,
                actorId, null, exceedingComparisonId, OffsetDateTime.now(clock));
        if (requested.notifications().isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "Ping을 받을 책임 정·부가 없습니다.");
        }
        return requested;
    }
}
