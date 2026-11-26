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

import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.BeanUtils;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;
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
import com.g1_3.cellsure.domain.notification.service.ReminderRule.ReminderType;
import com.g1_3.cellsure.domain.notification.service.ReminderService;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;

@ExtendWith(MockitoExtension.class)
class ReminderServiceTest {

    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final OffsetDateTime NOW = OffsetDateTime.now(CLOCK);
    static final String RULES = "{\"remind_after_days\": 5}";

    @Mock PingQueryRepository pingQueryRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock NotificationService notificationService;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock ReviewStages reviewStages;

    ReminderService service;

    @BeforeEach
    void setUp() {
        service = new ReminderService(pingQueryRepository, ledgerRepository, notificationService,
                documentVersionRepository, reviewStages, JsonMapper.builder().build(), CLOCK);
    }

    @Test
    void 조건에_맞는_버전만_원장을_잠그고_리마인드를_요청한다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(6), null, RULES),
                new ReminderCandidate(24L, 11L, 6L, NOW.minusDays(2), null, RULES)));
        givenStage(23L, Stage.REASON_PENDING);
        given(notificationService.request(new NotificationTarget(23L, 5L), NotificationKind.REMINDER,
                ReminderType.AFTER_PING.keySuffix(), null, null, null, NOW)).willReturn(new Requested(List.of(), 2));

        assertThat(service.remind()).isEqualTo(2);
        verify(ledgerRepository).findByIdForUpdate(10L);
        verify(ledgerRepository, never()).findByIdForUpdate(11L);
    }

    @Test
    void 소명_전이_아닌_버전은_리마인드하지_않는다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(6), null, RULES),
                new ReminderCandidate(24L, 11L, 6L, NOW.minusDays(6), null, RULES)));
        givenStage(23L, Stage.IN_QUEUE);
        givenStage(24L, Stage.GAPS_NOT_READY);

        assertThat(service.remind()).isZero();
        verify(notificationService, never()).request(any(), any(), any(), any(), any(), any(), any());
    }

    @Test
    void Ping_뒤_리마인드와_마감_전_리마인드는_종류별로_따로_요청한다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(6), NOW.plusDays(1),
                        "{\"remind_after_days\": 5, \"remind_before_due_days\": 2}")));
        givenStage(23L, Stage.REASON_PENDING);
        NotificationTarget target = new NotificationTarget(23L, 5L);
        given(notificationService.request(target, NotificationKind.REMINDER, "", null, null, null, NOW))
                .willReturn(new Requested(List.of(), 0));
        given(notificationService.request(target, NotificationKind.REMINDER, ":BEFORE_DUE", null, null, null, NOW))
                .willReturn(new Requested(List.of(), 2));

        assertThat(service.remind()).isEqualTo(2);
        verify(ledgerRepository).findByIdForUpdate(10L);
    }

    private void givenStage(long versionId, Stage stage) {
        DocumentVersion version = BeanUtils.instantiateClass(DocumentVersion.class);
        given(documentVersionRepository.findById(versionId)).willReturn(Optional.of(version));
        given(reviewStages.stageOf(version)).willReturn(stage);
    }

    @Test
    void 정책에_리마인드_일수가_없으면_보내지_않는다() {
        given(pingQueryRepository.findReminderCandidates()).willReturn(List.of(
                new ReminderCandidate(23L, 10L, 5L, NOW.minusDays(30), NOW.minusDays(1), "{}")));

        assertThat(service.remind()).isZero();
        verify(notificationService, never()).request(any(), any(), any(), any(), any(), any(), any());
    }
}
