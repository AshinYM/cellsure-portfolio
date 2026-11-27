package com.g1_3.cellsure.domain.gap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.ContributionDetailsResponse;
import com.g1_3.cellsure.domain.gap.dto.ContributionPage;
import com.g1_3.cellsure.domain.gap.dto.ContributionResponse;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewPage;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewResponse;
import com.g1_3.cellsure.domain.gap.entity.ChangeKind;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapAnalysisQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.gap.service.GapAnalysisService;
import com.g1_3.cellsure.domain.reason.dto.GapReasonResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;
import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

@ExtendWith(MockitoExtension.class)
class GapAnalysisServiceTest {

    static final long PLANNER = 8L;
    static final long CYCLE_ID = 4L;
    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");
    static final GapAnalysisFilter ALL = new GapAnalysisFilter(CYCLE_ID, null, null, null, null);

    @Mock UserQueryService userQueryService;
    @Mock CycleQueryRepository cycleQueryRepository;
    @Mock GapAnalysisQueryRepository gapAnalysisQueryRepository;
    @Mock GapComparisonRepository gapComparisonRepository;
    @Mock ParseViewQueryRepository parseViewQueryRepository;
    @Mock GapReasonRepository gapReasonRepository;
    @Mock ReasonViewAssembler reasonViewAssembler;
    @InjectMocks GapAnalysisService service;

    @BeforeEach
    void setUp() {
        lenient().when(cycleQueryRepository.findCycle(CYCLE_ID)).thenReturn(Optional.of(
                new CycleResponse(CYCLE_ID, 2026, LocalDate.of(2026, 9, 1), 1L, null, "OPEN", null, null, AT, 1)));
    }

    @Test
    void 갭과_그_비교_셀_행을_함께_모으고_다음_커서를_준다() {
        given(gapAnalysisQueryRepository.findExceedingGaps(ALL, null, 2))
                .willReturn(List.of(gap(301L, 80L, 501L, 601L), gap(302L, 80L, null, 602L)));
        GapComparison comparison = BeanUtils.instantiateClass(GapComparison.class);
        ReflectionTestUtils.setField(comparison, "id", 80L);
        given(gapComparisonRepository.findAllById(List.of(80L))).willReturn(List.of(comparison));
        given(parseViewQueryRepository.findCellsByIds(List.of(501L, 601L)))
                .willReturn(List.of(cell(501L, 101L), cell(601L, 201L)));
        given(parseViewQueryRepository.findRowsByIds(List.of(101L, 201L))).willReturn(List.of(row(101L), row(201L)));

        GapOverviewPage page = service.gaps(PLANNER, ALL, null, null, 1);

        verify(userQueryService).requirePlanner(PLANNER);
        GapOverviewResponse overview = page.overview();
        assertThat(overview.gaps()).extracting(GapCellResponse::gapCellId).containsExactly(301L);
        assertThat(overview.comparisons()).hasSize(1);
        assertThat(overview.cells()).extracting(CellResponse::cellValueId).containsExactly(501L, 601L);
        assertThat(overview.rows()).extracting(DataRowResponse::dataRowId).containsExactly(101L, 201L);
        assertThat(page.nextCursor()).isEqualTo("301");
    }

    @Test
    void 비교_기준_PLAN은_계획_대비_갭으로_거른다() {
        GapAnalysisFilter plan = new GapAnalysisFilter(CYCLE_ID, null, null, null, ComparisonKind.PLAN_VS_CURRENT);
        given(gapAnalysisQueryRepository.findExceedingGaps(plan, null, null)).willReturn(List.of());

        GapOverviewResponse overview = service.gaps(PLANNER, ALL, "PLAN", null, null).overview();

        assertThat(overview.gaps()).isEmpty();
    }

    @Test
    void 전월_전분기_전년_대비는_계산_규칙이_정해지지_않아_거부한다() {
        for (String basis : List.of("MOM", "QOQ", "YOY_MONTH", "YOY_QUARTER")) {
            assertError(() -> service.gaps(PLANNER, ALL, basis, null, null), ErrorCode.DECISION_REQUIRED);
        }
        verify(gapAnalysisQueryRepository, never()).findExceedingGaps(any(), any(), any());
    }

    @Test
    void 모르는_비교_기준이거나_PLAN과_추정_변경을_함께_고르면_잘못된_요청이다() {
        assertError(() -> service.gaps(PLANNER, ALL, "WOW", null, null), ErrorCode.INVALID_REQUEST);
        GapAnalysisFilter previous = new GapAnalysisFilter(CYCLE_ID, null, null, null,
                ComparisonKind.PREVIOUS_VS_CURRENT);
        assertError(() -> service.gaps(PLANNER, previous, "PLAN", null, null), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 경영기획이_아니거나_없는_회차면_거부한다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(userQueryService).requirePlanner(7L);
        assertError(() -> service.gaps(7L, ALL, null, null, null), ErrorCode.FORBIDDEN);

        given(cycleQueryRepository.findCycle(CYCLE_ID)).willReturn(Optional.empty());
        assertError(() -> service.reasons(PLANNER, ALL, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 소명_모아_보기는_찾은_소명을_ID_순서로_돌려준다() {
        GapReason reason = BeanUtils.instantiateClass(GapReason.class);
        ReflectionTestUtils.setField(reason, "id", 900L);
        given(gapAnalysisQueryRepository.findReasonIds(ALL, null, null)).willReturn(List.of(900L));
        given(gapReasonRepository.findAllById(List.of(900L))).willReturn(List.of(reason));
        ReasonView view = new ReasonView(new GapReasonResponse(900L, 22L, 7L, AT), List.of(), List.of(), List.of());
        given(reasonViewAssembler.views(List.of(reason))).willReturn(List.of(view));

        CursorPage<ReasonView> page = service.reasons(PLANNER, ALL, null, null);

        assertThat(page.items()).containsExactly(view);
        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void 요약_셀의_기여_세부를_셀_행과_함께_돌려준다() {
        given(parseViewQueryRepository.findCellsByIds(List.of(700L))).willReturn(List.of(cell(700L, 300L)));
        given(gapAnalysisQueryRepository.findContributions(700L, null, null)).willReturn(List.of(
                new ContributionResponse(1L, 700L, 501L, BigDecimal.ONE)));
        given(parseViewQueryRepository.findCellsByIds(List.of(501L))).willReturn(List.of(cell(501L, 101L)));
        given(parseViewQueryRepository.findRowsByIds(anyList())).willReturn(List.of(row(101L)));

        ContributionPage page = service.contributions(PLANNER, 700L, null, null);

        ContributionDetailsResponse details = page.details();
        assertThat(details.contributions()).hasSize(1);
        assertThat(details.cells()).extracting(CellResponse::cellValueId).containsExactly(501L);
        assertThat(details.rows()).extracting(DataRowResponse::dataRowId).containsExactly(101L);
    }

    @Test
    void 없는_셀의_기여는_404다() {
        given(parseViewQueryRepository.findCellsByIds(List.of(999L))).willReturn(List.of());

        assertError(() -> service.contributions(PLANNER, 999L, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 월_형식이_틀리면_잘못된_요청이다() {
        assertError(() -> GapAnalysisService.parseMonth("2026/09"), ErrorCode.INVALID_REQUEST);
        assertThat(GapAnalysisService.parseMonth("2026-09")).isEqualTo(YearMonth.of(2026, 9));
        assertThat(GapAnalysisService.parseMonth(null)).isNull();
    }

    private static void assertError(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode code) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(code));
    }

    private static GapCellResponse gap(long id, long comparisonId, Long baselineCellId, Long currentCellId) {
        return new GapCellResponse(id, comparisonId, baselineCellId, currentCellId, "K|2026-09-01|2026-09-30",
                ChangeKind.CHANGED, new BigDecimal("25000"), new BigDecimal("0.1"), true);
    }

    private static CellResponse cell(long id, long rowId) {
        return new CellResponse(id, 61L, rowId, "F12", null, null, "MONTH", "ESTIMATE", "AMOUNT", "KRW_THOUSAND",
                new BigDecimal("25000"), "25,000", BigDecimal.ONE, "RECOGNIZED");
    }

    private static DataRowResponse row(long id) {
        return new DataRowResponse(id, 61L, 80L, 5L, 12, "K", "광고비", null, "DETAIL", null, null);
    }
}
