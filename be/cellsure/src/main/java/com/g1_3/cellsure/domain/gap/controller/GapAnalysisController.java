package com.g1_3.cellsure.domain.gap.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.gap.dto.ContributionDetailsResponse;
import com.g1_3.cellsure.domain.gap.dto.ContributionPage;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewPage;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewResponse;
import com.g1_3.cellsure.domain.gap.service.GapAnalysisService;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

@RestController
public class GapAnalysisController {

    private final GapAnalysisService gapAnalysisService;

    public GapAnalysisController(GapAnalysisService gapAnalysisService) {
        this.gapAnalysisService = gapAnalysisService;
    }

    /** API-GP-04 조직·계정·월 갭 모아 보기 */
    @GetMapping("/api/v1/gap-analysis")
    public ApiResponse<GapOverviewResponse> gaps(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @RequestParam(name = "organization_id", required = false) Long organizationId,
            @RequestParam(name = "account_key", required = false) String accountKey,
            @RequestParam(name = "period_month", required = false) String periodMonth,
            @RequestParam(name = "comparison_kind", required = false) String comparisonKind,
            @RequestParam(name = "comparison_basis", required = false) String comparisonBasis,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        GapAnalysisFilter filter = new GapAnalysisFilter(collectionCycleId, organizationId, accountKey,
                GapAnalysisService.parseMonth(periodMonth), GapAnalysisService.parseKind(comparisonKind));
        GapOverviewPage page = gapAnalysisService.gaps(userId, filter, comparisonBasis, cursor, pageSize);
        return ApiResponse.withCursor(page.overview(), page.nextCursor());
    }

    /** API-GP-05 요약 셀의 기여 세부 출처 */
    @GetMapping("/api/v1/cells/{cellValueId}/contributions")
    public ApiResponse<ContributionDetailsResponse> contributions(@PathVariable Long cellValueId,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        ContributionPage page = gapAnalysisService.contributions(userId, cellValueId, cursor, pageSize);
        return ApiResponse.withCursor(page.details(), page.nextCursor());
    }

    /** API-GP-06 소명·소명 정리본 모아 보기 */
    @GetMapping("/api/v1/gap-analysis/reasons")
    public ApiResponse<List<ReasonView>> reasons(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @RequestParam(name = "organization_id", required = false) Long organizationId,
            @RequestParam(name = "account_key", required = false) String accountKey,
            @RequestParam(name = "period_month", required = false) String periodMonth,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        GapAnalysisFilter filter = new GapAnalysisFilter(collectionCycleId, organizationId, accountKey,
                GapAnalysisService.parseMonth(periodMonth), null);
        CursorPage<ReasonView> page = gapAnalysisService.reasons(userId, filter, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }
}
