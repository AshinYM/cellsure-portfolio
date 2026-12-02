package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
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
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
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
class ReviewDecisionServiceTest {

    static final long LEDGER_ID = 10L;
    static final long VERSION_ID = 21L;
    static final long PARSE_RUN_ID = 40L;
    static final long UPLOADER_ID = 7L;
    static final long PLANNER_ID = 8L;
    static final long PREVIOUS_APPROVAL_ID = 500L;
    static final long NEW_EVENT_ID = 501L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock CycleLockGuard cycleLockGuard;
    @Mock CycleCloseService cycleCloseService;
    @Mock
    LedgerRepository ledgerRepository;

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ReviewEventRepository reviewEventRepository;

    @Mock
    UserQueryService userQueryService;

    @Mock
    AuditEventRepository auditEventRepository;

    @Mock
    NotificationService notificationService;

    @Mock
    ReviewStages reviewStages;

    ReviewDecisionService service;
    Ledger ledger;
    DocumentVersion version;

    @BeforeEach
    void setUp() {
        service = new ReviewDecisionService(ledgerRepository, documentVersionRepository, reviewEventRepository,
                userQueryService, auditEventRepository, notificationService, reviewStages, CLOCK, cycleLockGuard,
                new LedgerLocks(documentVersionRepository, ledgerRepository), cycleCloseService);
        ledger = TestEntities.ledger(LEDGER_ID, 3L, PREVIOUS_APPROVAL_ID);
        version = TestEntities.version(VERSION_ID, LEDGER_ID, 2, WorkflowStatus.PENDING_REVIEW, UPLOADER_ID);
        lenient().when(documentVersionRepository.findLedgerIdById(VERSION_ID)).thenReturn(Optional.of(LEDGER_ID));
        lenient().when(ledgerRepository.findByIdForUpdate(LEDGER_ID)).thenReturn(Optional.of(ledger));
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(documentVersionRepository.existsParseRun(VERSION_ID, PARSE_RUN_ID)).thenReturn(true);
        lenient().when(reviewStages.stageOf(version)).thenReturn(ReviewStages.Stage.IN_QUEUE);
        lenient().when(reviewEventRepository.save(any())).thenAnswer(invocation -> {
            ReviewEvent saved = invocation.getArgument(0);
            ReflectionTestUtils.setField(saved, "id", NEW_EVENT_ID);
            return saved;
        });
    }

    @Test
    void 승인하면_사건을_남기고_버전은_승인_원장의_현재_반영_승인이_바뀐다() {
        ReviewDecisionResponse response = service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID);

        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.APPROVED);
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(NEW_EVENT_ID);
        assertThat(response.event().reviewEventAction()).isEqualTo(ReviewAction.APPROVE);
        assertThat(response.event().reviewEventFromStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(response.event().reviewEventToStatus()).isEqualTo(WorkflowStatus.APPROVED);
        assertThat(response.event().previousApprovalReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);
        assertThat(response.event().parseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(response.event().appUserId()).isEqualTo(PLANNER_ID);
        assertThat(response.ledger().currentReviewEventId()).isEqualTo(NEW_EVENT_ID);
        verify(ledgerRepository).flush();
        assertThat(audit().getAction()).isEqualTo("VERSION_APPROVED");
    }

    @Test
    void 계획_기준선이_없는_원장의_첫_승인은_연초_계획_기준선이_된다() {
        service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID);

        assertThat(ledger.getPlanReviewEventId()).isEqualTo(NEW_EVENT_ID);
    }

    @Test
    void 계획_기준선이_있으면_다음_승인은_기준선을_바꾸지_않는다() {
        ReflectionTestUtils.setField(ledger, "planReviewEventId", 300L);

        ReviewDecisionResponse response = service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID);

        assertThat(ledger.getPlanReviewEventId()).isEqualTo(300L);
        assertThat(response.ledger().planReviewEventId()).isEqualTo(300L);
    }

    @Test
    void 경영기획이_아니면_승인도_반려도_FORBIDDEN() {
        given(userQueryService.requirePlanner(UPLOADER_ID + 100))
                .willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        assertRejected(() -> service.approve(VERSION_ID, PARSE_RUN_ID, 1, UPLOADER_ID + 100), ErrorCode.FORBIDDEN);
        assertRejected(() -> service.reject(VERSION_ID, PARSE_RUN_ID, "사유", 1, UPLOADER_ID + 100),
                ErrorCode.FORBIDDEN);
    }

    @Test
    void 반려하면_사유와_함께_사건을_남기고_원장의_현재_반영_승인은_그대로다() {
        ReviewDecisionResponse response = service.reject(VERSION_ID, PARSE_RUN_ID, "광고비 근거 부족", 1, PLANNER_ID);

        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.REJECTED);
        assertThat(response.event().reviewEventAction()).isEqualTo(ReviewAction.REJECT);
        assertThat(response.event().reviewEventReviewComment()).isEqualTo("광고비 근거 부족");
        assertThat(response.event().parseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);
        assertThat(audit().getAction()).isEqualTo("VERSION_REJECTED");
        assertThat(audit().getTargetKey()).isEqualTo(String.valueOf(VERSION_ID));
        verify(notificationService).request(new NotificationTarget(VERSION_ID, ledger.getOrganizationId()),
                NotificationKind.REJECTED, PLANNER_ID, NEW_EVENT_ID, null, OffsetDateTime.now(CLOCK));
    }

    @Test
    void 승인은_알림을_보내지_않는다() {
        service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID);

        verifyNoInteractions(notificationService);
    }

    @Test
    void 반려_사유가_없으면_INVALID_REQUEST() {
        assertRejected(() -> service.reject(VERSION_ID, PARSE_RUN_ID, " ", 1, PLANNER_ID), ErrorCode.INVALID_REQUEST);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
    }

    @Test
    void 올린_사람이_반려하면_SELF_REVIEW_FORBIDDEN() {
        assertRejected(() -> service.reject(VERSION_ID, PARSE_RUN_ID, "사유", 1, UPLOADER_ID),
                ErrorCode.SELF_REVIEW_FORBIDDEN);
    }

    @Test
    void 올린_사람이_승인하면_SELF_REVIEW_FORBIDDEN() {
        assertRejected(() -> service.approve(VERSION_ID, PARSE_RUN_ID, 1, UPLOADER_ID),
                ErrorCode.SELF_REVIEW_FORBIDDEN);
    }

    @Test
    void 화면이_읽은_row_version이_다르면_CONFLICT() {
        assertRejected(() -> service.approve(VERSION_ID, PARSE_RUN_ID, 5, PLANNER_ID), ErrorCode.CONFLICT);
    }

    @Test
    void 검토_대기가_아닌_버전은_CONFLICT() {
        version.supersede(99L, UPLOADER_ID, TestEntities.AT);

        assertRejected(() -> service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID), ErrorCode.CONFLICT);
    }

    @Test
    void 소명_전이나_갭_계산_전인_버전은_승인도_반려도_CONFLICT() {
        for (ReviewStages.Stage stage : List.of(ReviewStages.Stage.REASON_PENDING,
                ReviewStages.Stage.GAPS_NOT_READY)) {
            given(reviewStages.stageOf(version)).willReturn(stage);

            assertRejected(() -> service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID), ErrorCode.CONFLICT);
            assertRejected(() -> service.reject(VERSION_ID, PARSE_RUN_ID, "사유", 1, PLANNER_ID), ErrorCode.CONFLICT);
        }
    }

    @Test
    void 다른_버전의_수치_실행이면_INVALID_REQUEST() {
        given(documentVersionRepository.existsParseRun(VERSION_ID, 41L)).willReturn(false);

        assertRejected(() -> service.approve(VERSION_ID, 41L, 1, PLANNER_ID), ErrorCode.INVALID_REQUEST);
    }

    private void assertRejected(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode expected) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
        verify(reviewEventRepository, never()).save(any());
        verify(auditEventRepository, never()).save(any());
        verifyNoInteractions(notificationService);
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);
    }

    private AuditEvent audit() {
        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        return audit.getValue();
    }
}
