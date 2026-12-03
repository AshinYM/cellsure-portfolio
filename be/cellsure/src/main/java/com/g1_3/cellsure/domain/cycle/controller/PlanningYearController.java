package com.g1_3.cellsure.domain.cycle.controller;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.cycle.dto.PlanningYearOpenRequest;
import com.g1_3.cellsure.domain.cycle.dto.PlanningYearResponse;
import com.g1_3.cellsure.domain.cycle.service.PlanningYearService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/planning-years")
public class PlanningYearController {

    private final PlanningYearService planningYearService;

    public PlanningYearController(PlanningYearService planningYearService) {
        this.planningYearService = planningYearService;
    }

    /** API-SY-07 계획연도 개설. 경영기획 사람 로그인만(서비스 키는 403). */
    @PostMapping
    public ApiResponse<PlanningYearResponse> open(@RequestBody(required = false) PlanningYearOpenRequest request,
            @CurrentUserId Long userId) {
        ServicePrincipals.requirePerson("계획연도 개설은 경영기획이 로그인해 합니다.");
        return ApiResponse.ok(planningYearService.open(userId, request));
    }
}
