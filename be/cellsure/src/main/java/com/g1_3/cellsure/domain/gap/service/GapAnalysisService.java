package com.g1_3.cellsure.domain.gap.service;

import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Stream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.ContributionDetailsResponse;
import com.g1_3.cellsure.domain.gap.dto.ContributionPage;
import com.g1_3.cellsure.domain.gap.dto.ContributionResponse;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.dto.GapComparisonResponse;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewPage;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewResponse;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.repository.GapAnalysisQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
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

/**
 * 경영기획용 갭 분석(API-GP-04·05·06, FR-M2-10·16). 경영기획만 본다.
 * - 회차 제출 대상마다 현재 제출본의 최근 성공 실행에서 기준을 넘은 갭만 모은다
 * - 비교 기준 5종 중 PLAN(계획비)은 저장된 계획 대비 갭이다. MOM·QOQ·YOY_MONTH·YOY_QUARTER는
 *   전기 값을 어디서 어떻게 잡을지(전년 실적 블록, 분기 합산) 계산 규칙이 정해지지 않아 DECISION_REQUIRED다.
 *   갭 탐지·Ping은 기존 두 갭만 한다(11/9)
 * - 쪽 크기를 생략하면 한 번에 모두 준다(D-24)
 */
@Service
@Transactional(readOnly = true)
public class GapAnalysisService {

    static final String PLAN_BASIS = "PLAN";
    static final Set<String> UNDECIDED_BASES = Set.of("MOM", "QOQ", "YOY_MONTH", "YOY_QUARTER");

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final GapAnalysisQueryRepository gapAnalysisQueryRepository;
    private final GapComparisonRepository gapComparisonRepository;
    private final ParseViewQueryRepository parseViewQueryRepository;
    private final GapReasonRepository gapReasonRepository;
    private final ReasonViewAssembler reasonViewAssembler;

    public GapAnalysisService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            GapAnalysisQueryRepository gapAnalysisQueryRepository, GapComparisonRepository gapComparisonRepository,
            ParseViewQueryRepository parseViewQueryRepository, GapReasonRepository gapReasonRepository,
            ReasonViewAssembler reasonViewAssembler) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.gapAnalysisQueryRepository = gapAnalysisQueryRepository;
        this.gapComparisonRepository = gapComparisonRepository;
        this.parseViewQueryRepository = parseViewQueryRepository;
        this.gapReasonRepository = gapReasonRepository;
        this.reasonViewAssembler = reasonViewAssembler;
    }

    /** API-GP-04 */
    public GapOverviewPage gaps(long actorId, GapAnalysisFilter filter, String comparisonBasis, Long cursor,
            Integer pageSize) {
        userQueryService.requirePlanner(actorId);
        GapAnalysisFilter applied = applyBasis(filter, comparisonBasis);
        requireCycle(filter.collectionCycleId());
        CursorPage.fetchLimit(pageSize);

        List<GapCellResponse> fetched = gapAnalysisQueryRepository.findExceedingGaps(applied, cursor,
                pageSize == null ? null : pageSize + 1);
        CursorPage<GapCellResponse> page = CursorPage.of(fetched, pageSize, GapCellResponse::gapCellId);
        List<GapCellResponse> gaps = page.items();

        List<GapComparisonResponse> comparisons = gaps.isEmpty() ? List.of()
                : gapComparisonRepository.findAllById(gaps.stream().map(GapCellResponse::gapComparisonId).distinct()
                        .toList()).stream().map(GapComparisonResponse::from)
                        .sorted(Comparator.comparing(GapComparisonResponse::gapComparisonId)).toList();
        List<CellResponse> cells = parseViewQueryRepository.findCellsByIds(gaps.stream()
                .flatMap(g -> Stream.of(g.baselineCellValueId(), g.currentCellValueId()))
                .filter(Objects::nonNull).distinct().sorted().toList());
        return new GapOverviewPage(new GapOverviewResponse(comparisons, gaps, cells, rowsOf(cells)),
                page.nextCursor());
    }

    /** API-GP-06 */
    public CursorPage<ReasonView> reasons(long actorId, GapAnalysisFilter filter, Long cursor, Integer pageSize) {
        userQueryService.requirePlanner(actorId);
        requireCycle(filter.collectionCycleId());
        CursorPage.fetchLimit(pageSize);

        List<Long> fetched = gapAnalysisQueryRepository.findReasonIds(filter, cursor,
                pageSize == null ? null : pageSize + 1);
        CursorPage<Long> page = CursorPage.of(fetched, pageSize, Long::longValue);
        List<GapReason> reasons = page.items().isEmpty() ? List.of()
                : gapReasonRepository.findAllById(page.items()).stream()
                        .sorted(Comparator.comparing(GapReason::getId)).toList();
        return new CursorPage<>(reasonViewAssembler.views(reasons), page.nextCursor());
    }

    /** API-GP-05. 요약 셀이 어떤 세부 셀을 더해 만들어졌는지 보여 준다. */
    public ContributionPage contributions(long actorId, long summaryCellValueId, Long cursor, Integer pageSize) {
        userQueryService.requirePlanner(actorId);
        if (parseViewQueryRepository.findCellsByIds(List.of(summaryCellValueId)).isEmpty()) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
        CursorPage.fetchLimit(pageSize);

        List<ContributionResponse> fetched = gapAnalysisQueryRepository.findContributions(summaryCellValueId, cursor,
                pageSize == null ? null : pageSize + 1);
        CursorPage<ContributionResponse> page = CursorPage.of(fetched, pageSize,
                ContributionResponse::cellContributionId);
        List<CellResponse> cells = parseViewQueryRepository.findCellsByIds(page.items().stream()
                .map(ContributionResponse::detailCellValueId).distinct().sorted().toList());
        return new ContributionPage(new ContributionDetailsResponse(page.items(), cells, rowsOf(cells)),
                page.nextCursor());
    }

    /** period_month는 절대 연월 YYYY-MM이다. */
    public static YearMonth parseMonth(String value) {
        if (value == null) {
            return null;
        }
        try {
            return YearMonth.parse(value);
        } catch (DateTimeParseException e) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "period_month는 YYYY-MM 형식입니다.");
        }
    }

    public static ComparisonKind parseKind(String value) {
        if (value == null) {
            return null;
        }
        return Stream.of(ComparisonKind.values()).filter(kind -> kind.name().equals(value)).findFirst()
                .orElseThrow(() -> new BusinessException(ErrorCode.INVALID_REQUEST,
                        "comparison_kind는 PLAN_VS_CURRENT 또는 PREVIOUS_VS_CURRENT입니다."));
    }

    private static GapAnalysisFilter applyBasis(GapAnalysisFilter filter, String basis) {
        if (basis == null) {
            return filter;
        }
        if (UNDECIDED_BASES.contains(basis)) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "전월·전분기·전년 대비의 계산 규칙이 정해지지 않았습니다. 지금은 PLAN과 저장된 두 갭만 볼 수 있습니다.");
        }
        if (!PLAN_BASIS.equals(basis)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "comparison_basis는 PLAN, MOM, QOQ, YOY_MONTH, YOY_QUARTER 중 하나입니다.");
        }
        if (filter.comparisonKind() == ComparisonKind.PREVIOUS_VS_CURRENT) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "PLAN 기준과 추정 변경 갭을 함께 고를 수 없습니다.");
        }
        return new GapAnalysisFilter(filter.collectionCycleId(), filter.organizationId(), filter.accountKey(),
                filter.periodMonth(), ComparisonKind.PLAN_VS_CURRENT);
    }

    private List<DataRowResponse> rowsOf(List<CellResponse> cells) {
        return parseViewQueryRepository.findRowsByIds(cells.stream().map(CellResponse::dataRowId).distinct()
                .sorted().toList());
    }

    private void requireCycle(long collectionCycleId) {
        cycleQueryRepository.findCycle(collectionCycleId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }
}
