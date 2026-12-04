package com.g1_3.cellsure.domain.reason;

import static com.g1_3.cellsure.domain.reason.ReasonFixtures.ledger;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.member;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.reason;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.revision;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.user;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.version;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.groups.Tuple.tuple;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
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

import com.g1_3.cellsure.domain.version.service.LedgerLocks;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;
import com.g1_3.cellsure.global.error.ErrorDetail;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.reason.service.SubmittedRevisions;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.ReviewReason;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewReasonRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class ReviewRequestServiceTest {

    static final long VERSION_ID = 23L;
    static final long LEDGER_ID = 10L;
    static final long ORG_ID = 5L;
    static final long WRITER = 7L;
    static final long OUTSIDER = 9L;
    static final long PARSE_RUN_ID = 61L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-16T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock CycleLockGuard cycleLockGuard;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock GapReasonRepository gapReasonRepository;
    @Mock ReasonRevisionRepository reasonRevisionRepository;
    @Mock ReviewEventRepository reviewEventRepository;
    @Mock ReviewReasonRepository reviewReasonRepository;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;
    @Mock UserQueryService userQueryService;
    @Mock OrganizationMemberRepository organizationMemberRepository;
    @Mock AuditEventRepository auditEventRepository;
    @Mock ReasonGapRepository reasonGapRepository;
    @Mock ReviewStages reviewStages;
    @Mock NotificationService notificationService;

    ReviewRequestService service;
    DocumentVersion version;
    ReasonRevision first;
    ReasonRevision second;

    @BeforeEach
    void setUp() {
        SubmittedRevisions submittedRevisions = new SubmittedRevisions(gapReasonRepository, reasonRevisionRepository,
                reasonGapRepository, reviewEventRepository, reviewReasonRepository, reviewStages);
        service = new ReviewRequestService(documentVersionRepository, ledgerRepository, reviewEventRepository,
                reviewReasonRepository, parsedDataQueryRepository, userQueryService, organizationMemberRepository,
                auditEventRepository, reviewStages, submittedRevisions, CLOCK, cycleLockGuard,
                new LedgerLocks(documentVersionRepository, ledgerRepository), notificationService);
        version = version(VERSION_ID, LEDGER_ID, WorkflowStatus.PENDING_REVIEW);
        first = revision(950L, 900L, 2, ReasonKind.ORIGINAL);
        second = revision(960L, 901L, 1, ReasonKind.ORIGINAL);
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(documentVersionRepository.findLedgerIdById(VERSION_ID)).thenReturn(Optional.of(LEDGER_ID));
        lenient().when(ledgerRepository.findByIdForUpdate(LEDGER_ID)).thenReturn(Optional.of(ledger(LEDGER_ID, ORG_ID)));
        lenient().when(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).thenReturn("FULL_REVIEW");
        lenient().when(userQueryService.requireActiveUser(WRITER)).thenReturn(user(WRITER, UserRole.ORG_MEMBER));
        lenient().when(userQueryService.requireActiveUser(OUTSIDER)).thenReturn(user(OUTSIDER, UserRole.ORG_MEMBER));
        lenient().when(organizationMemberRepository.existsByAppUserIdAndOrganizationIdAndActiveTrue(WRITER, ORG_ID))
                .thenReturn(true);
        lenient().when(organizationMemberRepository.existsByAppUserIdAndOrganizationIdAndActiveTrue(OUTSIDER, ORG_ID))
                .thenReturn(false);
        lenient().when(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID))
                .thenReturn(List.of(reason(900L, VERSION_ID), reason(901L, VERSION_ID)));
        lenient().when(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(anyList()))
                .thenReturn(List.of(revision(940L, 900L, 1, ReasonKind.ORIGINAL), first, second));
        lenient().when(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID))
                .thenReturn(Optional.of(PARSE_RUN_ID));
        lenient().when(reviewStages.stageOf(version)).thenReturn(Stage.REASON_PENDING);
        lenient().when(reviewStages.exceedingGapCellIds(version)).thenReturn(List.of(301L, 302L));
        lenient().when(reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(anyList()))
                .thenReturn(List.of(ReasonGap.of(950L, 301L), ReasonGap.of(960L, 302L)));
        lenient().when(reviewEventRepository.save(any())).thenAnswer(invocation -> {
            ReviewEvent event = invocation.getArgument(0);
            ReflectionTestUtils.setField(event, "id", 700L);
            return event;
        });
    }

    @Test
    void 검토_요청을_하면_경영기획에게_검토_요청_도착_알림을_요청한다() {
        service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(950L, 960L), 1));

        verify(notificationService).requestReviewRequested(VERSION_ID, 700L, WRITER, OffsetDateTime.now(CLOCK));
    }

    @Test
    void 검토_요청은_검토_대기를_유지하는_제출_사건과_참고한_소명_개정을_남긴다() {
        ReviewDecisionResponse response = service.submit(VERSION_ID, WRITER,
                new ReviewSubmitRequest(List.of(950L, 960L), 1));

        ArgumentCaptor<ReviewEvent> event = ArgumentCaptor.forClass(ReviewEvent.class);
        verify(reviewEventRepository).save(event.capture());
        assertThat(event.getValue().getAction()).isEqualTo(ReviewAction.SUBMIT);
        assertThat(event.getValue().getFromStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(event.getValue().getToStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(event.getValue().getParseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(event.getValue().getAppUserId()).isEqualTo(WRITER);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(response.event().reviewEventId()).isEqualTo(700L);

        assertThat(savedLinks()).extracting(ReviewReason::getReviewEventId, ReviewReason::getGapReasonId,
                ReviewReason::getOriginalReasonRevisionId, ReviewReason::getPlanningReasonRevisionId)
                .containsExactly(tuple(700L, 900L, 950L, null), tuple(700L, 901L, 960L, null));
    }

    @Test
    void 제출한_소명_개정에_제출_시각을_기록하고_감사_기록을_남긴다() {
        service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(950L, 960L), 1));

        OffsetDateTime now = OffsetDateTime.now(CLOCK);
        assertThat(first.getSubmittedAt()).isEqualTo(now);
        assertThat(second.getSubmittedAt()).isEqualTo(now);
        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("REVIEW_REQUESTED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo(String.valueOf(VERSION_ID));
    }

    @Test
    void 기준_초과_갭을_모두_소명하지_않으면_REASON_INCOMPLETE와_누락_갭을_알린다() {
        given(reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(List.of(950L)))
                .willReturn(List.of(ReasonGap.of(950L, 301L)));

        assertThatThrownBy(() -> service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(950L), 1)))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.REASON_INCOMPLETE);
                    assertThat(e.getDetails()).containsExactly(new ErrorDetail.MissingReason(302L));
                });
        verify(reviewEventRepository, never()).save(any());
        assertThat(first.getSubmittedAt()).isNull();
    }

    @Test
    void 소명_없는_검토_요청은_모든_기준_초과_갭이_누락이다() {
        assertThatThrownBy(() -> service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(), 1)))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.REASON_INCOMPLETE);
                    assertThat(e.getDetails()).containsExactly(new ErrorDetail.MissingReason(301L),
                            new ErrorDetail.MissingReason(302L));
                });
    }

    @Test
    void 소명_전이_아니면_검토_요청은_CONFLICT다() {
        given(reviewStages.stageOf(version)).willReturn(Stage.IN_QUEUE);
        assertError(new ReviewSubmitRequest(List.of(950L, 960L), 1), WRITER, ErrorCode.CONFLICT);

        given(reviewStages.stageOf(version)).willReturn(Stage.GAPS_NOT_READY);
        assertError(new ReviewSubmitRequest(List.of(950L, 960L), 1), WRITER, ErrorCode.CONFLICT);
    }

    @Test
    void row_version이_없거나_같은_개정을_두_번_보내면_잘못된_요청이다() {
        assertError(new ReviewSubmitRequest(List.of(950L), null), WRITER, ErrorCode.INVALID_REQUEST);
        assertError(new ReviewSubmitRequest(List.of(950L, 950L), 1), WRITER, ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 화면이_읽은_row_version이_다르면_충돌이다() {
        assertError(new ReviewSubmitRequest(List.of(950L), 2), WRITER, ErrorCode.CONFLICT);
    }

    @Test
    void 제출_조직_담당자가_아니면_거부한다() {
        assertError(new ReviewSubmitRequest(List.of(950L), 1), OUTSIDER, ErrorCode.FORBIDDEN);
    }

    @Test
    void 대체됨_버전이나_최신이_아닌_반려본은_다시_검토_큐에_넣지_않는다() {
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.SUPERSEDED);
        assertError(new ReviewSubmitRequest(List.of(950L, 960L), 1), WRITER, ErrorCode.CONFLICT);

        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        given(reviewStages.isResubmittable(version)).willReturn(false);
        assertError(new ReviewSubmitRequest(List.of(950L, 960L), 1), WRITER, ErrorCode.CONFLICT);
    }

    @Test
    void 최신_반려본은_고친_개정과_직전에_낸_개정을_함께_실어_같은_버전을_다시_검토_대기로_올린다() {
        OffsetDateTime earlier = givenRejectedAfterSubmitOf(first);

        ReviewDecisionResponse response = service.submit(VERSION_ID, WRITER,
                new ReviewSubmitRequest(List.of(950L, 960L), 1));

        ArgumentCaptor<ReviewEvent> event = ArgumentCaptor.forClass(ReviewEvent.class);
        verify(reviewEventRepository).save(event.capture());
        assertThat(event.getValue().getAction()).isEqualTo(ReviewAction.SUBMIT);
        assertThat(event.getValue().getFromStatus()).isEqualTo(WorkflowStatus.REJECTED);
        assertThat(event.getValue().getToStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(response.version().documentVersionId()).isEqualTo(VERSION_ID);
        assertThat(savedLinks()).extracting(ReviewReason::getReviewEventId, ReviewReason::getOriginalReasonRevisionId)
                .containsExactly(tuple(700L, 950L), tuple(700L, 960L));
        assertThat(first.getSubmittedAt()).isEqualTo(earlier);
        assertThat(second.getSubmittedAt()).isEqualTo(OffsetDateTime.now(CLOCK));
        verify(auditEventRepository).save(any());
    }

    @Test
    void 반려_뒤_소명_하나를_둘로_나누어_다시_요청할_수_있다() {
        // 900의 원문 945가 301·302를 함께 소명해 제출됐고, 반려 뒤 900은 301만(946), 새 소명 902가 302를(980) 맡는다.
        ReasonRevision merged = revision(945L, 900L, 1, ReasonKind.ORIGINAL);
        ReasonRevision narrowed = revision(946L, 900L, 2, ReasonKind.ORIGINAL);
        ReasonRevision split = revision(980L, 902L, 1, ReasonKind.ORIGINAL);
        givenRejectedAfterSubmitOf(merged);
        given(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID))
                .willReturn(List.of(reason(900L, VERSION_ID), reason(902L, VERSION_ID)));
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(anyList()))
                .willReturn(List.of(merged, narrowed, split));
        given(reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(List.of(946L, 980L)))
                .willReturn(List.of(ReasonGap.of(946L, 301L), ReasonGap.of(980L, 302L)));

        service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(946L, 980L), 1));

        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        assertThat(savedLinks()).extracting(ReviewReason::getGapReasonId, ReviewReason::getOriginalReasonRevisionId)
                .containsExactly(tuple(900L, 946L), tuple(902L, 980L));
    }

    @Test
    void 반려_뒤_일부만_소명한_재요청은_REASON_INCOMPLETE이고_반려를_유지한다() {
        givenRejectedAfterSubmitOf(first);
        given(reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(List.of(950L)))
                .willReturn(List.of(ReasonGap.of(950L, 301L)));

        assertThatThrownBy(() -> service.submit(VERSION_ID, WRITER, new ReviewSubmitRequest(List.of(950L), 1)))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.REASON_INCOMPLETE);
                    assertThat(e.getDetails()).containsExactly(new ErrorDetail.MissingReason(302L));
                });
        verify(reviewEventRepository, never()).save(any());
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.REJECTED);
    }

    @Test
    void 반려본_재요청에도_직전_검토_요청에_없던_제출_개정은_다시_싣지_않는다() {
        givenRejectedAfterSubmitOf(first);
        ReflectionTestUtils.setField(second, "submittedAt", OffsetDateTime.now(CLOCK).minusDays(3));

        assertError(new ReviewSubmitRequest(List.of(950L, 960L), 1), WRITER, ErrorCode.CONFLICT);
    }

    @Test
    void 이_버전_소명의_최신_원문_개정만_제출할_수_있다() {
        // 940은 같은 소명의 옛 원문이다.
        assertError(new ReviewSubmitRequest(List.of(940L), 1), WRITER, ErrorCode.CONFLICT);
        // 999는 이 버전 소명의 개정이 아니다.
        assertError(new ReviewSubmitRequest(List.of(999L), 1), WRITER, ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 정리본_개정은_제출하지_않는다() {
        ReasonRevision planning = revision(970L, 901L, 2, ReasonKind.PLANNING);
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(anyList()))
                .willReturn(List.of(first, second, planning));

        assertError(new ReviewSubmitRequest(List.of(970L), 1), WRITER, ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 이미_제출한_개정은_다시_제출하지_않는다() {
        ReflectionTestUtils.setField(first, "submittedAt", OffsetDateTime.now(CLOCK).minusDays(1));

        assertError(new ReviewSubmitRequest(List.of(950L), 1), WRITER, ErrorCode.CONFLICT);
    }

    @Test
    void 첨부2_3_버전에는_검토_요청을_하지_않는다() {
        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn("PARSE_ONLY");

        assertError(new ReviewSubmitRequest(List.of(950L), 1), WRITER, ErrorCode.INVALID_REQUEST);
    }

    /** 950을 실은 검토 요청 뒤 반려된 최신 반려본. 960은 반려 뒤 새로 쓴 미제출 개정이다. */
    private OffsetDateTime givenRejectedAfterSubmitOf(ReasonRevision submitted) {
        OffsetDateTime earlier = OffsetDateTime.now(CLOCK).minusDays(1);
        ReflectionTestUtils.setField(submitted, "submittedAt", earlier);
        DocumentVersion history = version(VERSION_ID, LEDGER_ID, WorkflowStatus.PENDING_REVIEW);
        ReviewEvent submit = history.submit(PARSE_RUN_ID, WRITER, earlier);
        ReflectionTestUtils.setField(submit, "id", 600L);
        ReviewEvent reject = history.reject(PARSE_RUN_ID, "근거 부족", 8L, earlier);
        ReflectionTestUtils.setField(reject, "id", 601L);
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        given(reviewStages.isResubmittable(version)).willReturn(true);
        lenient().when(reviewEventRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID))
                .thenReturn(List.of(submit, reject));
        lenient().when(reviewReasonRepository.findByReviewEventIdInOrderByIdAsc(List.of(600L)))
                .thenReturn(List.of(ReviewReason.of(600L, submitted.getGapReasonId(), submitted.getId(), null)));
        return earlier;
    }

    private void assertError(ReviewSubmitRequest request, long actorId, ErrorCode code) {
        assertThatThrownBy(() -> service.submit(VERSION_ID, actorId, request))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(code);
        verify(reviewEventRepository, never()).save(any());
    }

    @SuppressWarnings("unchecked")
    private List<ReviewReason> savedLinks() {
        ArgumentCaptor<List<ReviewReason>> links = ArgumentCaptor.forClass(List.class);
        verify(reviewReasonRepository).saveAll(links.capture());
        return links.getValue();
    }
}
