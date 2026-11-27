package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;
import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.entity.GapCell;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapCellRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.NotificationRepository;
import com.g1_3.cellsure.domain.reason.dto.GapReasonResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository.VersionParseRun;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

@ExtendWith(MockitoExtension.class)
class SubmissionServiceTest {

    static final long ACTOR = 8L;
    static final long CYCLE_ID = 4L;
    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");

    @Mock CycleQueryRepository cycleQueryRepository;
    @Mock VersionAccessService versionAccessService;
    @Mock LedgerRepository ledgerRepository;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock ReviewEventRepository reviewEventRepository;
    @Mock GapReasonRepository gapReasonRepository;
    @Mock ReasonViewAssembler reasonViewAssembler;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;
    @Mock GapComparisonRepository gapComparisonRepository;
    @Mock GapCellRepository gapCellRepository;
    @Mock NotificationRepository notificationRepository;
    @InjectMocks SubmissionService service;

    DocumentVersion rejected;
    DocumentVersion pending;

    @BeforeEach
    void setUp() {
        lenient().when(cycleQueryRepository.findCycle(CYCLE_ID)).thenReturn(Optional.of(
                new CycleResponse(CYCLE_ID, 2026, LocalDate.of(2026, 9, 1), 1L, null, "OPEN", null, null, AT, 1)));
        lenient().when(versionAccessService.visibleOrganizationIds(ACTOR)).thenReturn(Optional.empty());
        lenient().when(cycleQueryRepository.findTargets(CYCLE_ID, null, null, null, null))
                .thenReturn(List.of(target(70L, 10L), target(71L, 11L)));
        lenient().when(ledgerRepository.findAllById(anyList())).thenReturn(List.of(ledger(10L), ledger(11L)));
        rejected = version(21L, 10L, 70L, 1, WorkflowStatus.REJECTED);
        pending = version(22L, 10L, 70L, 2, WorkflowStatus.PENDING_REVIEW);
        lenient().when(documentVersionRepository.findByCycleTargetIdInOrderByVersionNoAsc(anyList()))
                .thenReturn(List.of(rejected, pending));
        lenient().when(reviewEventRepository.findByDocumentVersionIdInOrderByIdAsc(anyList()))
                .thenReturn(List.of(event(500L, 21L), event(501L, 22L)));
        GapReason reason = BeanUtils.instantiateClass(GapReason.class);
        ReflectionTestUtils.setField(reason, "id", 900L);
        ReflectionTestUtils.setField(reason, "documentVersionId", 22L);
        lenient().when(gapReasonRepository.findByDocumentVersionIdInOrderByIdAsc(List.of(22L))).thenReturn(List.of(reason));
        lenient().when(reasonViewAssembler.views(List.of(reason))).thenReturn(List.of(
                new ReasonView(new GapReasonResponse(900L, 22L, 7L, AT), List.of(), List.of(), List.of())));
        lenient().when(parsedDataQueryRepository.findLatestSucceededParseRunIds(List.of(22L)))
                .thenReturn(List.of(new VersionParseRun(22L, 61L)));
        GapComparison comparison = BeanUtils.instantiateClass(GapComparison.class);
        ReflectionTestUtils.setField(comparison, "id", 80L);
        ReflectionTestUtils.setField(comparison, "currentParseRunId", 61L);
        lenient().when(gapComparisonRepository.findByCurrentParseRunIdInOrderByIdAsc(Set.of(61L)))
                .thenReturn(List.of(comparison));
        GapCell cell = BeanUtils.instantiateClass(GapCell.class);
        ReflectionTestUtils.setField(cell, "id", 301L);
        ReflectionTestUtils.setField(cell, "gapComparisonId", 80L);
        lenient().when(gapCellRepository.findByGapComparisonIdInOrderByIdAsc(Set.of(80L))).thenReturn(List.of(cell));
        Notification notification = Notification.request(22L, 40L, NotificationKind.PING, "22:7:PING", null, null,
                80L, AT);
        ReflectionTestUtils.setField(notification, "id", 1L);
        lenient().when(notificationRepository.findByDocumentVersionIdInOrderByIdAsc(anyList()))
                .thenReturn(List.of(notification));
    }

    @Test
    void 제출_대상마다_버전_판단_사건_알림은_전부_소명과_갭은_현재_제출본_것을_모은다() {
        CursorPage<SubmissionResponse> page = service.list(ACTOR, CYCLE_ID, null, null, null, null);

        SubmissionResponse submitted = page.items().getFirst();
        assertThat(submitted.target().cycleTargetId()).isEqualTo(70L);
        assertThat(submitted.ledger().ledgerId()).isEqualTo(10L);
        assertThat(submitted.versions()).extracting(DocumentVersionResponse::documentVersionId)
                .containsExactly(21L, 22L);
        assertThat(submitted.reviewEvents()).extracting(ReviewEventResponse::reviewEventId)
                .containsExactly(500L, 501L);
        assertThat(submitted.reasons()).extracting(view -> view.reason().gapReasonId()).containsExactly(900L);
        assertThat(submitted.gaps()).extracting(GapCellResponse::gapCellId).containsExactly(301L);
        assertThat(submitted.notifications()).hasSize(1);
        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void 아직_올리지_않은_제출_대상은_빈_목록으로_보여_준다() {
        SubmissionResponse notYet = service.list(ACTOR, CYCLE_ID, null, null, null, null).items().get(1);

        assertThat(notYet.target().cycleTargetId()).isEqualTo(71L);
        assertThat(notYet.versions()).isEmpty();
        assertThat(notYet.reasons()).isEmpty();
        assertThat(notYet.gaps()).isEmpty();
    }

    @Test
    void 상태로_거르면_현재_제출본이_그_상태인_대상만_남는다() {
        assertThat(service.list(ACTOR, CYCLE_ID, null, "PENDING_REVIEW", null, null).items())
                .extracting(s -> s.target().cycleTargetId()).containsExactly(70L);
        assertThat(service.list(ACTOR, CYCLE_ID, null, "APPROVED", null, null).items()).isEmpty();
    }

    @Test
    void 쪽_크기를_넘기면_다음_커서를_준다() {
        given(cycleQueryRepository.findTargets(CYCLE_ID, null, null, null, 2))
                .willReturn(List.of(target(70L, 10L), target(71L, 11L)));

        assertThat(service.list(ACTOR, CYCLE_ID, null, null, null, 1).nextCursor()).isEqualTo("70");
    }

    @Test
    void 조직_담당자는_자기_조직_대상만_본다() {
        given(versionAccessService.visibleOrganizationIds(7L)).willReturn(Optional.of(Set.of(5L)));
        given(cycleQueryRepository.findTargets(CYCLE_ID, Set.of(5L), null, null, null)).willReturn(List.of());

        assertThat(service.list(7L, CYCLE_ID, null, null, null, null).items()).isEmpty();
    }

    @Test
    void 남의_조직을_골라_보면_거부한다() {
        given(versionAccessService.visibleOrganizationIds(7L)).willReturn(Optional.of(Set.of(5L)));

        assertError(() -> service.list(7L, CYCLE_ID, 6L, null, null, null), ErrorCode.FORBIDDEN);
    }

    @Test
    void 없는_상태_코드나_없는_회차는_거부한다() {
        assertError(() -> service.list(ACTOR, CYCLE_ID, null, "SUBMITTED", null, null), ErrorCode.INVALID_REQUEST);
        given(cycleQueryRepository.findCycle(99L)).willReturn(Optional.empty());
        assertError(() -> service.list(ACTOR, 99L, null, null, null, null), ErrorCode.NOT_FOUND);
    }

    private static void assertError(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode code) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(code));
    }

    private static CycleTargetResponse target(long id, long ledgerId) {
        return new CycleTargetResponse(id, CYCLE_ID, ledgerId, AT);
    }

    private static Ledger ledger(long id) {
        Ledger ledger = BeanUtils.instantiateClass(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", id);
        return ledger;
    }

    private static DocumentVersion version(long id, long ledgerId, long targetId, int no, WorkflowStatus status) {
        DocumentVersion version = DocumentVersion.create(ledgerId, 1L, targetId, no, null, null, "", 9, status, 7L, AT);
        ReflectionTestUtils.setField(version, "id", id);
        return version;
    }

    private static ReviewEvent event(long id, long versionId) {
        ReviewEvent event = BeanUtils.instantiateClass(ReviewEvent.class);
        ReflectionTestUtils.setField(event, "id", id);
        ReflectionTestUtils.setField(event, "documentVersionId", versionId);
        return event;
    }
}
