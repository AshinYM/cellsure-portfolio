package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository.ReminderCandidate;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.notification.service.ReminderService;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;

@ExtendWith(MockitoExtension.class)
class ReminderServiceTest {

    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final OffsetDateTime NOW = OffsetDateTime.now(CLOCK);
    static final String RULES = "{\"remind_after_ping_days\": 5}";

    @Mock PingQueryRepository pingQueryRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock NotificationService notificationService;

    ReminderService service;

    @BeforeEach
    void setUp() {
        service = new ReminderService(pingQueryRepository, ledgerRepository, notificationService,
                JsonMapper.builder().build(), CLOCK);
    }

    @Test
    void 조건에_맞는_버전만_원장을_잠그고_리마인드를_요청한다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(6), null, RULES),
                new ReminderCandidate(24L, 11L, 6L, NOW.minusDays(2), null, RULES)));
        given(notificationService.request(new NotificationTarget(23L, 5L), NotificationKind.REMINDER, null, null,
                null, NOW)).willReturn(new Requested(List.of(), 2));

        assertThat(service.remind()).isEqualTo(2);
        verify(ledgerRepository).findByIdForUpdate(10L);
        verify(ledgerRepository, never()).findByIdForUpdate(11L);
    }

    @Test
    void 정책에_리마인드_일수가_없으면_보내지_않는다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(30), NOW.minusDays(1), "{}")));

        assertThat(service.remind()).isZero();
        verify(notificationService, never()).request(any(), any(), any(), any(), any(), any());
    }
}
