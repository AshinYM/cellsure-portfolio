package com.g1_3.cellsure.domain.gap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.entity.GapCell;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapCellRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.service.GapCalculationService;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.ConfirmedValueChange;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.ComparableCell;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class GapCalculationServiceTest {

    static final long VERSION_ID = 23L;
    static final long LEDGER_ID = 10L;
    static final long CYCLE_TARGET_ID = 70L;
    static final long ORG_ID = 5L;
    static final long CURRENT_RUN = 43L;
    static final long PLAN_EVENT = 400L;
    static final long PLAN_RUN = 41L;
    static final long BASELINE_EVENT = 501L;
    static final long BASELINE_RUN = 42L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final LocalDate MAY = LocalDate.of(2026, 5, 1);

    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock ReviewEventRepository reviewEventRepository;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;
    @Mock GapContextQueryRepository gapContextQueryRepository;
    @Mock GapComparisonRepository gapComparisonRepository;
    @Mock GapCellRepository gapCellRepository;
    @Mock NotificationService notificationService;
    @Mock ParseResultRepository parseResultRepository;

    GapCalculationService service;
    DocumentVersion version;

    @BeforeEach
    void setUp() {
        service = new GapCalculationService(documentVersionRepository, ledgerRepository, reviewEventRepository,
                parsedDataQueryRepository, gapContextQueryRepository, gapComparisonRepository, gapCellRepository,
                notificationService, parseResultRepository, CLOCK);
        version = DocumentVersion.create(LEDGER_ID, 1L, CYCLE_TARGET_ID, 3, 22L, BASELINE_EVENT, "", null,
                WorkflowStatus.PENDING_REVIEW, 7L, OffsetDateTime.now(CLOCK));
        ReflectionTestUtils.setField(version, "id", VERSION_ID);
        given(documentVersionRepository.findById(VERSION_ID)).willAnswer(i -> Optional.of(version));
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger(PLAN_EVENT)));
        lenient().when(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).thenReturn("FULL_REVIEW");
        // 실제 알림 서비스는 null을 돌려주지 않는다. 기본은 책임 정·부 한 명에게 요청된 상태.
        lenient().when(notificationService.request(any(), any(), any(), any(), any(), any()))
                .thenReturn(new Requested(List.of(Notification.request(VERSION_ID, 61L, NotificationKind.PING,
                        "k", null, null, 900L, OffsetDateTime.now(CLOCK))), 1));
        lenient().when(gapComparisonRepository.save(any())).thenAnswer(i -> {
            GapComparison saved = i.getArgument(0);
            ReflectionTestUtils.setField(saved, "id", saved.getComparisonKind().ordinal() + 900L);
            return saved;
        });
    }

    @Test
    void 계획_대비와_추정_변경_두_비교를_저장하고_계획_기준선을_버전에_고정한다() {
        givenReadyToCalculate();

        List<GapComparison> comparisons = service.calculate(VERSION_ID);

        assertThat(comparisons).extracting(GapComparison::getComparisonKind)
                .containsExactly(ComparisonKind.PLAN_VS_CURRENT, ComparisonKind.PREVIOUS_VS_CURRENT);
        assertThat(comparisons).extracting(GapComparison::getBaselineParseRunId).containsExactly(PLAN_RUN, BASELINE_RUN);
        assertThat(comparisons).allSatisfy(c -> {
            assertThat(c.getCurrentParseRunId()).isEqualTo(CURRENT_RUN);
            assertThat(c.getCycleTargetId()).isEqualTo(CYCLE_TARGET_ID);
        });
        assertThat(version.getPlanBaselineReviewEventId()).isEqualTo(PLAN_EVENT);

        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<GapCell>> saved = ArgumentCaptor.forClass(List.class);
        verify(gapCellRepository, org.mockito.Mockito.times(2)).saveAll(saved.capture());
        assertThat(saved.getAllValues().get(0)).singleElement()
                .satisfies(c -> assertThat(c.getDeltaValue()).isEqualByComparingTo("50"));
        assertThat(saved.getAllValues().get(1)).singleElement()
                .satisfies(c -> assertThat(c.getDeltaValue()).isEqualByComparingTo("10"));
    }

    @Test
    void 기준을_넘은_셀이_있으면_두_비교에_걸려도_자동_Ping은_한_번이다() {
        // 경계는 초과(>)라서 +10이 걸리려면 기준이 10 미만이어야 한다(GD-20)
        givenReadyToCalculate(
                new GapPolicyResponse(1L, 1, null, new BigDecimal("9"), "OR", null, null, 8L, OffsetDateTime.now(CLOCK)));

        service.calculate(VERSION_ID);

        // 계획 대비 +50, 추정 변경 +10 모두 금액 기준 9 초과. 원인 비교는 먼저 걸린 계획 대비(900)
        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<GapCell>> saved = ArgumentCaptor.forClass(List.class);
        verify(gapCellRepository, org.mockito.Mockito.times(2)).saveAll(saved.capture());
        assertThat(saved.getAllValues()).flatExtracting(cells -> cells).allMatch(GapCell::isExceedsThreshold);
        verify(notificationService).request(new NotificationTarget(VERSION_ID, ORG_ID), NotificationKind.PING, null,
                null, 900L, OffsetDateTime.now(CLOCK));
    }

    @Test
    void 자동_Ping을_받을_책임_정_부가_없어도_갭_계산은_실패하지_않는다() {
        givenReadyToCalculate(
                new GapPolicyResponse(1L, 1, null, new BigDecimal("9"), "OR", null, null, 8L, OffsetDateTime.now(CLOCK)));
        given(notificationService.request(any(), any(), any(), any(), any(), any())).willReturn(new Requested(List.of(), 0));

        assertThat(service.calculate(VERSION_ID)).isNotEmpty();
    }

    @Test
    void 직전_승인본_대비_마감_실적_변동은_갭이_아니라_확인_필요로_남긴다() {
        givenReadyToCalculate();
        // 확정값 경고는 월별 추정 기준과 별개로 현재 반영 승인(파싱 47)에서 확인한다.
        Ledger ledger = ledger(PLAN_EVENT);
        ledger.changeCurrentApproval(44L, OffsetDateTime.now(CLOCK));
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger));
        given(reviewEventRepository.findById(44L)).willReturn(Optional.of(event(44L, 47L)));
        given(parsedDataQueryRepository.findCells(47L, null, null)).willReturn(List.of(actual(4L, "500")));
        given(parsedDataQueryRepository.findCells(CURRENT_RUN, null, null))
                .willReturn(List.of(cell(3L, "ESTIMATE", "150"), actual(5L, "520")));

        service.calculate(VERSION_ID);

        verify(parseResultRepository).insertConfirmedValueChanges(CURRENT_RUN, 47L, List.of(
                new ConfirmedValueChange(5L, "U11", Map.of(
                        "message", "마감된 실적이 승인본과 다릅니다: 500 → 520",
                        "period", "2025-03", "baseline_value", "500", "current_value", "520"))));
        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<GapCell>> saved = ArgumentCaptor.forClass(List.class);
        verify(gapCellRepository, org.mockito.Mockito.times(2)).saveAll(saved.capture());
        assertThat(saved.getAllValues().get(1)).singleElement()
                .satisfies(c -> assertThat(c.getDeltaValue()).isEqualByComparingTo("10"));
    }

    @Test
    void 직전_승인본이_없으면_확정값_변동을_보지_않는다() {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger(PLAN_EVENT)));
        ReflectionTestUtils.setField(version, "comparisonBaselineReviewEventId", null);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(CURRENT_RUN));
        given(gapContextQueryRepository.findPolicyForCycleTarget(CYCLE_TARGET_ID)).willReturn(Optional.of(policy()));
        given(reviewEventRepository.findById(PLAN_EVENT)).willReturn(Optional.of(event(PLAN_EVENT, PLAN_RUN)));
        given(parsedDataQueryRepository.findCells(any(), any(), any())).willReturn(List.of());

        service.calculate(VERSION_ID);

        verifyNoInteractions(parseResultRepository);
    }

    @Test
    void 기준을_넘은_셀이_없으면_자동_Ping을_보내지_않는다() {
        givenReadyToCalculate();

        service.calculate(VERSION_ID);

        verifyNoInteractions(notificationService);
    }

    @Test
    void 이미_계산한_수치_실행이면_다시_계산하지_않는다() {
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(CURRENT_RUN));
        GapComparison existing = GapComparison.create(CYCLE_TARGET_ID, CURRENT_RUN, BASELINE_RUN,
                ComparisonKind.PREVIOUS_VS_CURRENT, "gap-engine-0.1", OffsetDateTime.now(CLOCK));
        given(gapComparisonRepository.findByCurrentParseRunIdOrderByIdAsc(CURRENT_RUN)).willReturn(List.of(existing));

        assertThat(service.calculate(VERSION_ID)).containsExactly(existing);
        verify(gapCellRepository, never()).saveAll(anyList());
        verifyNoInteractions(notificationService);
    }

    @Test
    void 첨부2_3이나_회차에_귀속되지_않은_버전은_계산하지_않는다() {
        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn("PARSE_ONLY");
        assertThat(service.calculate(VERSION_ID)).isEmpty();

        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn("FULL_REVIEW");
        ReflectionTestUtils.setField(version, "cycleTargetId", null);
        assertThat(service.calculate(VERSION_ID)).isEmpty();
        verify(gapComparisonRepository, never()).save(any());
    }

    @Test
    void 기준_승인이_없는_종류는_건너뛴다() {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger(null)));
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(CURRENT_RUN));
        given(gapContextQueryRepository.findPolicyForCycleTarget(CYCLE_TARGET_ID)).willReturn(Optional.of(policy()));
        given(reviewEventRepository.findById(BASELINE_EVENT)).willReturn(Optional.of(event(BASELINE_EVENT, BASELINE_RUN)));
        given(parsedDataQueryRepository.findCells(any(), any(), any())).willReturn(List.of());

        assertThat(service.calculate(VERSION_ID)).extracting(GapComparison::getComparisonKind)
                .containsExactly(ComparisonKind.PREVIOUS_VS_CURRENT);
    }

    @Test
    void 성공한_파싱이_없으면_PROCESSING_FAILED_회차_정책이_없으면_DECISION_REQUIRED() {
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.empty());
        assertRejected(ErrorCode.PROCESSING_FAILED);

        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(CURRENT_RUN));
        given(gapContextQueryRepository.findPolicyForCycleTarget(CYCLE_TARGET_ID)).willReturn(Optional.empty());
        assertRejected(ErrorCode.DECISION_REQUIRED);
    }

    private void givenReadyToCalculate() {
        givenReadyToCalculate(policy());
    }

    private void givenReadyToCalculate(GapPolicyResponse policy) {
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(CURRENT_RUN));
        given(gapContextQueryRepository.findPolicyForCycleTarget(CYCLE_TARGET_ID)).willReturn(Optional.of(policy));
        given(reviewEventRepository.findById(PLAN_EVENT)).willReturn(Optional.of(event(PLAN_EVENT, PLAN_RUN)));
        given(reviewEventRepository.findById(BASELINE_EVENT)).willReturn(Optional.of(event(BASELINE_EVENT, BASELINE_RUN)));
        // 계획100·승인140·신규150 (FR-M2-08 예시)
        given(parsedDataQueryRepository.findCells(PLAN_RUN, null, null)).willReturn(List.of(cell(1L, "PLAN", "100")));
        given(parsedDataQueryRepository.findCells(BASELINE_RUN, null, null))
                .willReturn(List.of(cell(2L, "ESTIMATE", "140")));
        given(parsedDataQueryRepository.findCells(CURRENT_RUN, null, null))
                .willReturn(List.of(cell(3L, "ESTIMATE", "150")));
    }

    private void assertRejected(ErrorCode expected) {
        assertThatThrownBy(() -> service.calculate(VERSION_ID)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }

    private static Ledger ledger(Long planReviewEventId) {
        Ledger ledger = newInstance(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", LEDGER_ID);
        ReflectionTestUtils.setField(ledger, "organizationId", ORG_ID);
        ReflectionTestUtils.setField(ledger, "planReviewEventId", planReviewEventId);
        return ledger;
    }

    private static ReviewEvent event(long id, long parseRunId) {
        ReviewEvent event = newInstance(ReviewEvent.class);
        ReflectionTestUtils.setField(event, "id", id);
        ReflectionTestUtils.setField(event, "parseRunId", parseRunId);
        return event;
    }

    private static GapPolicyResponse policy() {
        return new GapPolicyResponse(1L, 1, null, null, "OR", null, null, 8L, OffsetDateTime.now(CLOCK));
    }

    private static ComparableCell cell(long id, String valueType, String value) {
        return new ComparableCell("T-01", new CellResponse(id, 1L, id, "E5", MAY, MAY.withDayOfMonth(31), "MONTH",
                valueType, "AMOUNT", "KRW_THOUSAND", new BigDecimal(value), value, BigDecimal.ONE, "RECOGNIZED"));
    }

    private static ComparableCell actual(long id, String value) {
        LocalDate march = LocalDate.of(2025, 3, 1);
        return new ComparableCell("T-02", new CellResponse(id, 1L, id, "U11", march, march.withDayOfMonth(31), "MONTH",
                "ACTUAL", "AMOUNT", "KRW_THOUSAND", new BigDecimal(value), value, BigDecimal.ONE, "RECOGNIZED"));
    }

    private static <T> T newInstance(Class<T> type) {
        try {
            var constructor = type.getDeclaredConstructor();
            constructor.setAccessible(true);
            return constructor.newInstance();
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }
}
