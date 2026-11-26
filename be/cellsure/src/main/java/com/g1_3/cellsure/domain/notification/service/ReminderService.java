package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository.ReminderCandidate;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.ReminderRule.ReminderType;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;

/**
 * Ping을 받고도 소명을 내지 않은 담당자에게 리마인드를 요청한다(FR-M3-03).
 * 대상은 제출 상태가 소명 전인 버전이다. 조회 SQL은 후보를 미리 거르고, 최종 판단은 ReviewStages 하나로 한다(CELL-157).
 * 리마인드는 수신자마다 Ping 뒤·마감 전 종류별로 한 번이다(CELL-204). 반복 발송(키에 날짜 포함)은 D-10 미결이다.
 * 리마인드 일수는 회차 정책이 아니라 최신 정책에서 읽어, 설정 화면에서 저장하면 다음 실행부터 적용된다(조회 SQL).
 * 주기 실행은 {@link ReminderScheduler}가 맡는다.
 */
@Service
public class ReminderService {

    private final PingQueryRepository pingQueryRepository;
    private final LedgerRepository ledgerRepository;
    private final NotificationService notificationService;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewStages reviewStages;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public ReminderService(PingQueryRepository pingQueryRepository, LedgerRepository ledgerRepository,
            NotificationService notificationService, DocumentVersionRepository documentVersionRepository,
            ReviewStages reviewStages, JsonMapper jsonMapper, Clock clock) {
        this.pingQueryRepository = pingQueryRepository;
        this.ledgerRepository = ledgerRepository;
        this.notificationService = notificationService;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewStages = reviewStages;
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    /** 새로 요청한 리마인드 건수를 돌려준다. */
    @Transactional
    public int remind() {
        OffsetDateTime now = OffsetDateTime.now(clock);
        int created = 0;
        for (ReminderCandidate candidate : pingQueryRepository.findReminderCandidates()) {
            ReminderRule rule = ReminderRule.from(
                    candidate.pingRules() == null ? null : jsonMapper.readTree(candidate.pingRules()));
            List<ReminderType> types = rule.dueTypes(candidate.firstPingAt(), candidate.dueAt(), now);
            if (types.isEmpty()) {
                continue;
            }
            ledgerRepository.findByIdForUpdate(candidate.ledgerId());
            if (!isReasonPending(candidate.documentVersionId())) {
                continue;
            }
            NotificationTarget target = new NotificationTarget(candidate.documentVersionId(),
                    candidate.organizationId());
            for (ReminderType type : types) {
                created += notificationService.request(target, NotificationKind.REMINDER, type.keySuffix(), null,
                        null, null, now).createdCount();
            }
        }
        return created;
    }

    private boolean isReasonPending(Long documentVersionId) {
        return documentVersionRepository.findById(documentVersionId)
                .map(version -> reviewStages.stageOf(version) == Stage.REASON_PENDING)
                .orElse(false);
    }
}
