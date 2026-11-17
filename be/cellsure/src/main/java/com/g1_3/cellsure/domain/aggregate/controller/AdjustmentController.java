package com.g1_3.cellsure.domain.aggregate.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentRequest;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.service.AdjustmentService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
public class AdjustmentController {

    private final AdjustmentService adjustmentService;

    public AdjustmentController(AdjustmentService adjustmentService) {
        this.adjustmentService = adjustmentService;
    }

    /**
     * API-AG-02 월별 Contingency 개정 이력.
     * shortcut: 회차당 개정이 많지 않아 커서 없이 전체를 준다(next_cursor는 항상 null). 개정이 수백 개가 되면 커서를 붙인다.
     */
    @GetMapping("/api/v1/adjustments")
    public ApiResponse<List<AdjustmentResponse>> history(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @CurrentUserId Long userId) {
        return ApiResponse.page(adjustmentService.history(userId, collectionCycleId), null);
    }

    /** API-AG-03 월별 Contingency 새 개정 저장 */
    @PostMapping("/api/v1/cycles/{collectionCycleId}/adjustments")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<AdjustmentResponse> save(@PathVariable Long collectionCycleId,
            @RequestBody AdjustmentRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(adjustmentService.save(userId, collectionCycleId, request));
    }
}
