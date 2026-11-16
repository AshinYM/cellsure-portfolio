package com.g1_3.cellsure.domain.gap.controller;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.PolicyRevisionRequest;
import com.g1_3.cellsure.domain.gap.dto.PolicyView;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/gap-policies")
public class GapPolicyController {

    private final GapPolicyService gapPolicyService;

    public GapPolicyController(GapPolicyService gapPolicyService) {
        this.gapPolicyService = gapPolicyService;
    }

    /** API-GP-02 현재·차기 회차 기준 조회 */
    @GetMapping
    public ApiResponse<PolicyView> policies(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(gapPolicyService.policies(userId, collectionCycleId));
    }

    /** API-GP-03 새 기준 개정 저장 */
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<GapPolicyResponse> revise(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @RequestBody PolicyRevisionRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(gapPolicyService.revise(userId, collectionCycleId, request));
    }
}
