package com.g1_3.cellsure.domain.aggregate.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService;
import com.g1_3.cellsure.domain.gap.service.GapAnalysisService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
public class AggregateController {

    private final AggregateService aggregateService;

    public AggregateController(AggregateService aggregateService) {
        this.aggregateService = aggregateService;
    }

    /** API-AG-01 현재 승인 구성의 전사 집계 */
    @GetMapping("/api/v1/aggregates")
    public ApiResponse<AggregateResponse> aggregate(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @RequestParam(name = "account_key", required = false) String accountKey,
            @RequestParam(name = "period_month", required = false) String periodMonth,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(aggregateService.aggregate(userId, collectionCycleId, accountKey,
                GapAnalysisService.parseMonth(periodMonth)));
    }
}
