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
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.dto.ApprovalResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.ApprovalService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class ApprovalServiceTest {

    static final long LEDGER_ID = 10L;
    static final long VERSION_ID = 21L;
    static final long PARSE_RUN_ID = 40L;
    static final long UPLOADER_ID = 7L;
    static final long PLANNER_ID = 8L;
    static final long PREVIOUS_APPROVAL_ID = 500L;
    static final long NEW_EVENT_ID = 501L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock
    LedgerRepository ledgerRepository;

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ReviewEventRepository reviewEventRepository;

    ApprovalService service;
    Ledger ledger;
    DocumentVersion version;

    @BeforeEach
    void setUp() {
        service = new ApprovalService(ledgerRepository, documentVersionRepository, reviewEventRepository, CLOCK);
        ledger = TestEntities.ledger(LEDGER_ID, 3L, PREVIOUS_APPROVAL_ID);
        version = TestEntities.version(VERSION_ID, LEDGER_ID, 2, WorkflowStatus.PENDING_REVIEW, UPLOADER_ID);
        given(documentVersionRepository.findLedgerIdById(VERSION_ID)).willReturn(Optional.of(LEDGER_ID));
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger));
        given(documentVersionRepository.findById(VERSION_ID)).willReturn(Optional.of(version));
        lenient().when(documentVersionRepository.existsParseRun(VERSION_ID, PARSE_RUN_ID)).thenReturn(true);
        lenient().when(reviewEventRepository.save(any())).thenAnswer(invocation -> {
            ReviewEvent saved = invocation.getArgument(0);
            ReflectionTestUtils.setField(saved, "id", NEW_EVENT_ID);
            return saved;
        });
    }

    @Test
    void 승인하면_사건을_남기고_버전은_승인_원장의_현재_반영_승인이_바뀐다() {
        ApprovalResponse response = service.approve(VERSION_ID, PARSE_RUN_ID, 1, PLANNER_ID);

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
    void 다른_버전의_수치_실행이면_INVALID_REQUEST() {
        given(documentVersionRepository.existsParseRun(VERSION_ID, 41L)).willReturn(false);

        assertRejected(() -> service.approve(VERSION_ID, 41L, 1, PLANNER_ID), ErrorCode.INVALID_REQUEST);
    }

    private void assertRejected(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode expected) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
        verify(reviewEventRepository, never()).save(any());
        assertThat(ledger.getCurrentReviewEventId()).isEqualTo(PREVIOUS_APPROVAL_ID);
    }
}
