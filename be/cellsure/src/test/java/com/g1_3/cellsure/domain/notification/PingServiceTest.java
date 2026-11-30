package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.service.LedgerLocks;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.notification.service.PingService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class PingServiceTest {

    static final long VERSION_ID = 23L;
    static final long LEDGER_ID = 10L;
    static final long ORG_ID = 5L;
    static final long UPLOADER = 7L;
    static final long PLANNER = 8L;
    static final long EXCEEDING_COMPARISON = 31L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock CycleLockGuard cycleLockGuard;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock PingQueryRepository pingQueryRepository;
    @Mock NotificationService notificationService;
    @Mock UserQueryService userQueryService;

    PingService service;

    @BeforeEach
    void setUp() {
        service = new PingService(ledgerRepository, pingQueryRepository,
                notificationService, userQueryService, CLOCK, cycleLockGuard, new LedgerLocks(documentVersionRepository, ledgerRepository));
        Ledger ledger = BeanUtils.instantiateClass(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", LEDGER_ID);
        ReflectionTestUtils.setField(ledger, "organizationId", ORG_ID);
        DocumentVersion version = DocumentVersion.create(LEDGER_ID, 1L, 70L, 3, 22L, 501L, "", null,
                WorkflowStatus.PENDING_REVIEW, UPLOADER, OffsetDateTime.now(CLOCK));
        ReflectionTestUtils.setField(version, "id", VERSION_ID);
        lenient().when(documentVersionRepository.findLedgerIdById(VERSION_ID)).thenReturn(Optional.of(LEDGER_ID));
        lenient().when(ledgerRepository.findByIdForUpdate(LEDGER_ID)).thenReturn(Optional.of(ledger));
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).thenReturn("FULL_REVIEW");
        lenient().when(pingQueryRepository.findFirstExceedingComparisonId(VERSION_ID)).thenReturn(Optional.of(EXCEEDING_COMPARISON));
    }

    @Test
    void 수동_Ping은_자동_Ping처럼_처음_기준을_넘은_비교를_남겨_책임_정_부에게_요청한다() {
        Notification sent = Notification.request(VERSION_ID, 61L, NotificationKind.PING, "23:7:PING", PLANNER, null,
                EXCEEDING_COMPARISON, OffsetDateTime.now(CLOCK));
        given(notificationService.request(new NotificationTarget(VERSION_ID, ORG_ID), NotificationKind.PING, PLANNER,
                null, EXCEEDING_COMPARISON, OffsetDateTime.now(CLOCK))).willReturn(new Requested(List.of(sent), 1));

        assertThat(service.ping(VERSION_ID, PLANNER).notifications()).containsExactly(sent);
    }

    @Test
    void 첨부2_3에는_보내지_않는다() {
        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn("PARSE_ONLY");

        assertRejected(PLANNER, ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 기준을_넘은_갭이_없으면_미결이라_DECISION_REQUIRED() {
        given(pingQueryRepository.findFirstExceedingComparisonId(VERSION_ID)).willReturn(Optional.empty());

        assertRejected(PLANNER, ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 경영기획이_직접_올린_파일도_자동_Ping처럼_조직_책임_정_부에게_보낸다() {
        Notification sent = Notification.request(VERSION_ID, 61L, NotificationKind.PING, "23:7:PING", UPLOADER, null,
                EXCEEDING_COMPARISON, OffsetDateTime.now(CLOCK));
        given(notificationService.request(new NotificationTarget(VERSION_ID, ORG_ID), NotificationKind.PING, UPLOADER,
                null, EXCEEDING_COMPARISON, OffsetDateTime.now(CLOCK))).willReturn(new Requested(List.of(sent), 1));

        assertThat(service.ping(VERSION_ID, UPLOADER).notifications()).containsExactly(sent);
    }

    @Test
    void 경영기획이_아니면_FORBIDDEN() {
        given(userQueryService.requirePlanner(9L)).willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        assertRejected(9L, ErrorCode.FORBIDDEN);
    }

    @Test
    void 받을_책임_정_부가_없으면_INVALID_REQUEST() {
        given(notificationService.request(any(), any(), any(), any(), any(), any()))
                .willReturn(new Requested(List.of(), 0));

        assertThatThrownBy(() -> service.ping(VERSION_ID, PLANNER))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
    }

    private void assertRejected(long actorId, ErrorCode expected) {
        assertThatThrownBy(() -> service.ping(VERSION_ID, actorId))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(expected));
        verify(notificationService, never()).request(any(), any(), any(), any(), any(), any());
    }
}
