package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;

import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Limit;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.dto.BaselineResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.BaselineService;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class BaselineServiceTest {

    static final long LEDGER_ID = 10L;

    @Mock
    LedgerRepository ledgerRepository;

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ReviewEventRepository reviewEventRepository;

    @Mock
    ParsedDataQueryRepository parsedDataQueryRepository;

    @InjectMocks
    BaselineService service;

    @Test
    void 기본은_원장이_현재_반영_중인_승인이고_그때_승인한_수치_실행을_함께_준다() {
        givenLedger(501L);
        givenApproval(501L, 21L, LEDGER_ID, 40L);
        ParseRunResponse parseRun = new ParseRunResponse(40L, 21L, 3L, "0.1.0", "SUCCEEDED", 10, 9, null, null);
        given(parsedDataQueryRepository.findParseRun(40L)).willReturn(Optional.of(parseRun));

        BaselineResponse baseline = service.baseline(LEDGER_ID, null, null);

        assertThat(baseline.reviewEvent().reviewEventId()).isEqualTo(501L);
        assertThat(baseline.version().documentVersionId()).isEqualTo(21L);
        assertThat(baseline.parseRun()).isEqualTo(parseRun);
    }

    @Test
    void 승인_사건을_지정하면_그_승인본을_돌려준다() {
        givenLedger(501L);
        givenApproval(400L, 20L, LEDGER_ID, null);

        BaselineResponse baseline = service.baseline(LEDGER_ID, 400L, null);

        assertThat(baseline.reviewEvent().reviewEventId()).isEqualTo(400L);
        assertThat(baseline.parseRun()).isNull();
    }

    @Test
    void 다른_원장의_승인이면_NOT_FOUND() {
        givenLedger(501L);
        givenApproval(900L, 90L, 99L, null);

        assertRejected(() -> service.baseline(LEDGER_ID, 900L, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 아직_승인본이_없으면_NOT_FOUND() {
        givenLedger(null);

        assertRejected(() -> service.baseline(LEDGER_ID, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 시점_지정은_의미가_미결이라_DECISION_REQUIRED_승인과_함께면_INVALID_REQUEST() {
        assertRejected(() -> service.baseline(LEDGER_ID, null, "2026-05-01"), ErrorCode.DECISION_REQUIRED);
        assertRejected(() -> service.baseline(LEDGER_ID, 1L, "2026-05-01"), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 승인_목록은_최신순_커서로_나눈다() {
        givenLedger(null);
        given(reviewEventRepository.findLedgerEvents(eq(LEDGER_ID), eq(ReviewAction.APPROVE), eq(null),
                eq(Limit.of(3)))).willReturn(List.of(approval(503L, 23L), approval(502L, 22L), approval(501L, 21L)));

        Page<ReviewEventResponse> page = service.approvals(LEDGER_ID, null, 2);

        assertThat(page.items()).extracting(ReviewEventResponse::reviewEventId).containsExactly(503L, 502L);
        assertThat(page.nextCursor()).isEqualTo("502");
    }

    @Test
    void 승인_목록_page_size를_생략하면_전체다() {
        givenLedger(null);
        given(reviewEventRepository.findLedgerEvents(eq(LEDGER_ID), eq(ReviewAction.APPROVE), eq(null), any()))
                .willReturn(List.of(approval(501L, 21L)));

        Page<ReviewEventResponse> page = service.approvals(LEDGER_ID, null, null);

        assertThat(page.items()).hasSize(1);
        assertThat(page.nextCursor()).isNull();
    }

    private void givenLedger(Long currentReviewEventId) {
        given(ledgerRepository.findById(LEDGER_ID))
                .willReturn(Optional.of(TestEntities.ledger(LEDGER_ID, 3L, currentReviewEventId)));
    }

    private void givenApproval(long eventId, long versionId, long versionLedgerId, Long parseRunId) {
        DocumentVersion version = TestEntities.version(versionId, versionLedgerId, 1, WorkflowStatus.APPROVED, 7L);
        ReviewEvent event = approval(eventId, versionId);
        ReflectionTestUtils.setField(event, "parseRunId", parseRunId);
        given(reviewEventRepository.findById(eventId)).willReturn(Optional.of(event));
        given(documentVersionRepository.findById(versionId)).willReturn(Optional.of(version));
    }

    private static ReviewEvent approval(long eventId, long versionId) {
        DocumentVersion pending = TestEntities.version(versionId, LEDGER_ID, 1, WorkflowStatus.PENDING_REVIEW, 7L);
        ReviewEvent event = pending.approve(40L, null, 8L, TestEntities.AT);
        ReflectionTestUtils.setField(event, "id", eventId);
        return event;
    }

    private static void assertRejected(org.assertj.core.api.ThrowableAssert.ThrowingCallable call,
            ErrorCode expected) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
