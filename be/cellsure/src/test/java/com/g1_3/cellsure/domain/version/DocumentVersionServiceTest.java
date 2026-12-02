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

import com.g1_3.cellsure.domain.version.dto.NewDocumentVersion;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.DocumentVersionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class DocumentVersionServiceTest {

    static final long LEDGER_ID = 10L;
    static final long TEMPLATE_ID = 3L;
    static final long NEW_VERSION_ID = 30L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock
    LedgerRepository ledgerRepository;

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ReviewEventRepository reviewEventRepository;

    DocumentVersionService service;

    @BeforeEach
    void setUp() {
        service = new DocumentVersionService(ledgerRepository, documentVersionRepository, reviewEventRepository,
                CLOCK);
        lenient().when(documentVersionRepository.save(any())).thenAnswer(invocation -> {
            DocumentVersion saved = invocation.getArgument(0);
            ReflectionTestUtils.setField(saved, "id", NEW_VERSION_ID);
            return saved;
        });
    }

    @Test
    void 첫_버전은_1번이고_이전_버전과_비교_기준이_없다() {
        givenLedger(null, "FULL_REVIEW");
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.empty());

        DocumentVersion created = service.create(request("연초 계획"));

        assertThat(created.getLedgerId()).isEqualTo(LEDGER_ID);
        assertThat(created.getVersionNo()).isEqualTo(1);
        assertThat(created.getPreviousDocumentVersionId()).isNull();
        assertThat(created.getComparisonBaselineReviewEventId()).isNull();
        assertThat(created.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(created.getAppUserId()).isEqualTo(7L);
        assertThat(created.getRowVersion()).isEqualTo(1);
        assertThat(created.getCreatedAt()).isEqualTo(OffsetDateTime.now(CLOCK));
    }

    @Test
    void 월별_재제출은_계보와_직전_달_마감_승인을_각각_고정한다() {
        // 앞서 올린 반려본과 이전 달 최종 승인본은 서로 다른 기준이다.
        givenLedger(500L, "FULL_REVIEW");
        DocumentVersion v2 = existingVersion(22L, 2, WorkflowStatus.REJECTED);
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.of(v2));

        given(reviewEventRepository.findPreviousMonthFinalApproval(LEDGER_ID, 45L)).willReturn(Optional.of(400L));

        DocumentVersion created = service.create(
                new NewDocumentVersion(LEDGER_ID, TEMPLATE_ID, 1L, 45L, "재제출", null, 7L));

        assertThat(created.getVersionNo()).isEqualTo(3);
        assertThat(created.getPreviousDocumentVersionId()).isEqualTo(22L);
        assertThat(created.getComparisonBaselineReviewEventId()).isEqualTo(400L);
    }

    @Test
    void 검토_대기본이_있으면_대체됨으로_바꾸고_대체_사건을_남긴다() {
        givenLedger(null, "FULL_REVIEW");
        DocumentVersion pending = existingVersion(21L, 1, WorkflowStatus.PENDING_REVIEW);
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID))
                .willReturn(Optional.of(pending));
        given(documentVersionRepository.findByLedgerIdAndWorkflowStatus(LEDGER_ID, WorkflowStatus.PENDING_REVIEW))
                .willAnswer(invocation -> List.of(pending, savedNewVersion()));

        service.create(request("수정본"));

        assertThat(pending.getWorkflowStatus()).isEqualTo(WorkflowStatus.SUPERSEDED);
        assertThat(pending.getSupersededByDocumentVersionId()).isEqualTo(NEW_VERSION_ID);
        ArgumentCaptor<ReviewEvent> event = ArgumentCaptor.forClass(ReviewEvent.class);
        verify(reviewEventRepository).save(event.capture());
        assertThat(event.getValue().getAction()).isEqualTo(ReviewAction.SUPERSEDE);
        assertThat(event.getValue().getDocumentVersionId()).isEqualTo(21L);
        assertThat(event.getValue().getFromStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(event.getValue().getToStatus()).isEqualTo(WorkflowStatus.SUPERSEDED);
        assertThat(event.getValue().getParseRunId()).isNull();
    }

    @Test
    void 첨부2_3_양식은_상태와_사건을_만들지_않는다() {
        givenLedger(null, "PARSE_ONLY");
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.empty());

        DocumentVersion created = service.create(request("Financial Target"));

        assertThat(created.getWorkflowStatus()).isNull();
        verify(documentVersionRepository, never()).findByLedgerIdAndWorkflowStatus(any(), any());
        verify(reviewEventRepository, never()).save(any());
    }

    @Test
    void 생성_사유를_생략하면_빈_문자열로_저장한다() {
        givenLedger(null, "FULL_REVIEW");
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.empty());

        assertThat(service.create(request(null)).getUploadComment()).isEmpty();
    }

    @Test
    void 원장이_없으면_NOT_FOUND() {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.empty());

        assertThatThrownBy(() -> service.create(request("x")))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
        verify(documentVersionRepository, never()).save(any());
    }

    @Test
    void 양식이_원장과_다르면_INVALID_REQUEST() {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(TestEntities.ledger(LEDGER_ID,
                TEMPLATE_ID, null)));
        NewDocumentVersion wrongTemplate = new NewDocumentVersion(LEDGER_ID, 99L, 1L, null, "x", null, 7L);

        assertThatThrownBy(() -> service.create(wrongTemplate))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        verify(documentVersionRepository, never()).save(any());
    }

    private void givenLedger(Long currentReviewEventId, String workflowScope) {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID))
                .willReturn(Optional.of(TestEntities.ledger(LEDGER_ID, TEMPLATE_ID, currentReviewEventId)));
        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn(workflowScope);
    }

    private static DocumentVersion savedNewVersion() {
        return existingVersion(NEW_VERSION_ID, 2, WorkflowStatus.PENDING_REVIEW);
    }

    private static DocumentVersion existingVersion(long id, int versionNo, WorkflowStatus status) {
        return TestEntities.version(id, LEDGER_ID, versionNo, status, 7L);
    }

    private static NewDocumentVersion request(String comment) {
        return new NewDocumentVersion(LEDGER_ID, TEMPLATE_ID, 1L, null, comment, null, 7L);
    }
}
