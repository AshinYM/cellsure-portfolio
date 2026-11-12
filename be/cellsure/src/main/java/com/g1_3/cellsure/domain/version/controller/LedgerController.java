package com.g1_3.cellsure.domain.version.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.LineageResponse;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerFilter;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerPage;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/ledgers")
public class LedgerController {

    private final LedgerQueryService ledgerQueryService;

    public LedgerController(LedgerQueryService ledgerQueryService) {
        this.ledgerQueryService = ledgerQueryService;
    }

    /** API-VE-01 허용 원장 선택 목록 */
    @GetMapping
    public ApiResponse<List<LedgerResponse>> list(
            @RequestParam(name = "organization_id", required = false) Long organizationId,
            @RequestParam(name = "template_id", required = false) Long templateId,
            @RequestParam(name = "ledger_planning_year", required = false) Integer planningYear,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize) {
        LedgerPage page = ledgerQueryService.list(
                new LedgerFilter(organizationId, templateId, planningYear), cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-VE-02 이전 버전순 계보·비교 기준·반영본 */
    @GetMapping("/{ledgerId}/lineage")
    public ApiResponse<LineageResponse> lineage(@PathVariable Long ledgerId) {
        return ApiResponse.ok(ledgerQueryService.lineage(ledgerId));
    }
}
