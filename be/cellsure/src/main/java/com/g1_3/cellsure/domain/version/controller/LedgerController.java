package com.g1_3.cellsure.domain.version.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.version.dto.BaselineResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.LineageResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.service.BaselineService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerFilter;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerPage;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/ledgers")
public class LedgerController {

    private final LedgerQueryService ledgerQueryService;
    private final BaselineService baselineService;
    private final VersionAccessService versionAccessService;

    public LedgerController(LedgerQueryService ledgerQueryService, BaselineService baselineService,
            VersionAccessService versionAccessService) {
        this.ledgerQueryService = ledgerQueryService;
        this.baselineService = baselineService;
        this.versionAccessService = versionAccessService;
    }

    /** API-VE-01 허용 원장 선택 목록 */
    @GetMapping
    public ApiResponse<List<LedgerResponse>> list(
            @RequestParam(name = "organization_id", required = false) Long organizationId,
            @RequestParam(name = "template_id", required = false) Long templateId,
            @RequestParam(name = "ledger_planning_year", required = false) Integer planningYear,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        LedgerFilter filter = new LedgerFilter(organizationId, templateId, planningYear,
                versionAccessService.visibleOrganizationIds(userId).orElse(null));
        LedgerPage page = ledgerQueryService.list(filter, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-VE-02 이전 버전순 계보·비교 기준·반영본 */
    @GetMapping("/{ledgerId}/lineage")
    public ApiResponse<LineageResponse> lineage(@PathVariable Long ledgerId, @CurrentUserId Long userId) {
        versionAccessService.requireLedger(userId, ledgerId);
        return ApiResponse.ok(ledgerQueryService.lineage(ledgerId));
    }

    /** API-VE-03 원장 승인 버전 목록 */
    @GetMapping("/{ledgerId}/approvals")
    public ApiResponse<List<ReviewEventResponse>> approvals(@PathVariable Long ledgerId,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        versionAccessService.requireLedger(userId, ledgerId);
        Page<ReviewEventResponse> page = baselineService.approvals(ledgerId, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-VE-04 최신 또는 지정 승인본 조회 */
    @GetMapping("/{ledgerId}/baseline")
    public ApiResponse<BaselineResponse> baseline(@PathVariable Long ledgerId,
            @RequestParam(name = "review_event_id", required = false) Long reviewEventId,
            @RequestParam(name = "as_of", required = false) String asOf,
            @CurrentUserId Long userId) {
        versionAccessService.requireLedger(userId, ledgerId);
        return ApiResponse.ok(baselineService.baseline(ledgerId, reviewEventId, asOf));
    }
}
