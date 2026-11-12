package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository.ReminderCandidate;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;

/**
 * Ping을 받고도 소명을 내지 않은 담당자에게 리마인드를 요청한다(FR-M3-03).
 * 키가 버전 + 수신자 + 종류라서 리마인드는 수신자마다 한 번이다. 반복 발송(키에 날짜 포함)은 D-10 미결이다.
 * 주기 실행은 {@link ReminderScheduler}가 맡는다.
 */
@Service
public class ReminderService {

    private final PingQueryRepository pingQueryRepository;
    private final LedgerRepository ledgerRepository;
    private final NotificationService notificationService;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public ReminderService(PingQueryRepository pingQueryRepository, LedgerRepository ledgerRepository,
            NotificationService notificationService, JsonMapper jsonMapper, Clock clock) {
        this.pingQueryRepository = pingQueryRepository;
        this.ledgerRepository = ledgerRepository;
        this.notificationService = notificationService;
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
            if (!rule.isDue(candidate.firstPingAt(), candidate.dueAt(), now)) {
                continue;
            }
            ledgerRepository.findByIdForUpdate(candidate.ledgerId());
            created += notificationService.request(
                    new NotificationTarget(candidate.documentVersionId(), candidate.organizationId()),
                    NotificationKind.REMINDER, null, null, null, now).createdCount();
        }
        return created;
    }
}
