package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.service.LedgerLocks;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class RevocationServiceTest {

    static final long LEDGER_ID = 10L;
    static final long VERSION_ID = 21L;
    static final long PARSE_RUN_ID = 40L;
    static final long UPLOADER_ID = 7L;
    static final long PLANNER_ID = 8L;
    static final long PREVIOUS_APPROVAL_ID = 500L;
    static final long APPROVAL_ID = 501L;
    static final long REVOKE_EVENT_ID = 502L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock CycleLockGuard cycleLockGuard;
    @Mock CycleCloseService cycleCloseService;
    @Mock LedgerRepository ledgerRepository;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock ReviewEventRepository reviewEventRepository;
    @Mock UserQueryService userQueryService;
    @Mock AuditEventRepository auditEventRepository;
    @Mock NotificationService notificationService;
    @Mock ReviewStages reviewStages;

    ReviewDecisionService service;
    Ledger ledger;
    DocumentVersion version;
    ReviewEvent approval;

    @BeforeEach
    void setUp() {
        service = new ReviewDecisionService(ledgerRepository, documentVersionRepository, reviewEventRepository,
                userQueryService, auditEventRepository, notificationService, reviewStages, CLOCK, cycleLockGuard,
                new LedgerLocks(documentVersionRepository, ledgerRepository), cycleCloseService);
        // v2를 승인해 원장의 현재 반영 승인이 501, 그 직전 승인이 500인 상태
        version = TestEntities.version(VERSION_ID, LEDGER_ID, 2, WorkflowStatus.PENDING_REVIEW, UPLOADER_ID);
        approval = withId(version.approve(PARSE_RUN_ID, PREVIOUS_APPROVAL_ID, PLANNER_ID, TestEntities.AT),
                APPROVAL_ID);
        ledger = TestEntities.ledger(LEDGER_ID, 3L, APPROVAL_ID);
        lenient().when(documentVersionRepository.findLedgerIdById(VERSION_ID)).thenReturn(Optional.of(LEDGER_ID));
        lenient().when(ledgerRepository.findByIdForUpdate(LEDGER_ID)).thenReturn(Optional.of(ledger));
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(reviewEventRepository.findById(APPROVAL_ID)).thenReturn(Optional.of(approval));
        lenient().when(documentVersionRepository.findByLedgerIdAndWorkflowStatus(LEDGER_ID,
                WorkflowStatus.PENDING_REVIEW)).thenReturn(List.of());
        lenient().when(reviewEventRepository.save(any()))
                .thenAnswer(invocation -> withId(invocation.getArgument(0), REVOKE_EVENT_ID));
    }

    @Test
    void 현재_반영_승인을_철회하면_버전은_승인_직전_상태로_원장은_직전_승인으로_돌아간다() {
        ReviewDecisionResponse response = service.revoke(VERSION_ID, APPROVAL_ID, null, 1, PLANNER_ID);

        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);
        assertThat(response.event().reviewEventAction()).isEqualTo(ReviewAction.REVOKE);
        assertThat(response.event().revokedReviewEventId()).isEqualTo(APPROVAL_ID);
        assertThat(response.event().reviewEventFromStatus()).isEqualTo(WorkflowStatus.APPROVED);
        assertThat(response.event().reviewEventToStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(response.event().parseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(response.ledger().currentReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("APPROVAL_REVOKED");
    }

    @Test
    void 최초_승인을_철회하면_원장의_현재_반영_승인이_비워진다() {
        DocumentVersion first = TestEntities.version(VERSION_ID, LEDGER_ID, 1, WorkflowStatus.PENDING_REVIEW,
                UPLOADER_ID);
        ReviewEvent firstApproval = withId(first.approve(PARSE_RUN_ID, null, PLANNER_ID, TestEntities.AT),
                APPROVAL_ID);
        given(documentVersionRepository.findById(VERSION_ID)).willReturn(Optional.of(first));
        given(reviewEventRepository.findById(APPROVAL_ID)).willReturn(Optional.of(firstApproval));

        service.revoke(VERSION_ID, APPROVAL_ID, "잘못 승인함", 1, PLANNER_ID);

        assertThat(ledger.getCurrentReviewEventId()).isNull();
    }

    @Test
    void 이미_철회된_승인은_CONFLICT() {
        given(reviewEventRepository.existsByRevokedReviewEventId(APPROVAL_ID)).willReturn(true);

        assertRejected(ErrorCode.CONFLICT);
    }

    @Test
    void 현재_반영이_아닌_옛_승인의_철회는_미결이라_DECISION_REQUIRED() {
        ReflectionTestUtils.setField(ledger, "currentReviewEventId", 600L);

        assertRejected(ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 이_승인을_비교_기준으로_둔_검토_대기_버전이_있으면_DECISION_REQUIRED() {
        given(documentVersionRepository.findByLedgerIdAndWorkflowStatus(LEDGER_ID, WorkflowStatus.PENDING_REVIEW))
                .willReturn(List.of(TestEntities.version(22L, LEDGER_ID, 3, WorkflowStatus.PENDING_REVIEW, 9L)));

        assertRejected(ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 계획_승인의_철회는_미결이라_DECISION_REQUIRED() {
        ReflectionTestUtils.setField(ledger, "planReviewEventId", APPROVAL_ID);

        assertRejected(ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 올린_사람의_철회는_미결이라_DECISION_REQUIRED() {
        assertThatThrownBy(() -> service.revoke(VERSION_ID, APPROVAL_ID, null, 1, UPLOADER_ID))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.DECISION_REQUIRED));
    }

    @Test
    void 다른_버전의_승인이나_승인이_아닌_사건은_INVALID_REQUEST() {
        DocumentVersion other = TestEntities.version(22L, LEDGER_ID, 3, WorkflowStatus.PENDING_REVIEW, 9L);
        ReviewEvent otherApproval = withId(other.approve(41L, APPROVAL_ID, PLANNER_ID, TestEntities.AT), 503L);
        given(reviewEventRepository.findById(503L)).willReturn(Optional.of(otherApproval));

        assertThatThrownBy(() -> service.revoke(VERSION_ID, 503L, null, 1, PLANNER_ID))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(APPROVAL_ID);
    }

    @Test
    void 화면이_읽은_row_version이_다르면_CONFLICT() {
        assertThatThrownBy(() -> service.revoke(VERSION_ID, APPROVAL_ID, null, 9, PLANNER_ID))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
    }

    private void assertRejected(ErrorCode expected) {
        Long pointerBefore = ledger.getCurrentReviewEventId();
        assertThatThrownBy(() -> service.revoke(VERSION_ID, APPROVAL_ID, null, 1, PLANNER_ID))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(expected));
        verify(reviewEventRepository, never()).save(any());
        verify(auditEventRepository, never()).save(any());
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.APPROVED);
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(pointerBefore);
    }

    private static <T> T withId(T entity, long id) {
        ReflectionTestUtils.setField(entity, "id", id);
        return entity;
    }
}
