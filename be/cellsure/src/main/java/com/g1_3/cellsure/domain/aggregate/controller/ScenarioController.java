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

import com.g1_3.cellsure.domain.aggregate.dto.ScenarioDifferenceResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioRequest;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioViewResponse;
import com.g1_3.cellsure.domain.aggregate.service.ScenarioService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
public class ScenarioController {

    private final ScenarioService scenarioService;

    public ScenarioController(ScenarioService scenarioService) {
        this.scenarioService = scenarioService;
    }

    /**
     * API-AG-04 저장 시나리오 목록.
     * shortcut: 회차당 시나리오가 많지 않아 커서 없이 전체를 준다(next_cursor는 항상 null). 많아지면 커서를 붙인다.
     */
    @GetMapping("/api/v1/scenarios")
    public ApiResponse<List<ScenarioResponse>> list(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @CurrentUserId Long userId) {
        return ApiResponse.page(scenarioService.list(userId, collectionCycleId), null);
    }

    /** API-AG-05 현재 상태 스냅샷으로 시나리오 저장 */
    @PostMapping("/api/v1/scenarios")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ScenarioViewResponse> save(@RequestBody ScenarioRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(scenarioService.save(userId, request));
    }

    /** API-AG-06 저장 구성·승인분·조정분 재현 */
    @GetMapping("/api/v1/scenarios/{scenarioId}")
    public ApiResponse<ScenarioViewResponse> get(@PathVariable Long scenarioId, @CurrentUserId Long userId) {
        return ApiResponse.ok(scenarioService.get(userId, scenarioId));
    }

    /** API-AG-07 두 시나리오의 승인분·조정분 비교 */
    @GetMapping("/api/v1/scenario-comparisons")
    public ApiResponse<ScenarioDifferenceResponse> compare(@RequestParam("left_scenario_id") Long leftScenarioId,
            @RequestParam("right_scenario_id") Long rightScenarioId, @CurrentUserId Long userId) {
        return ApiResponse.ok(scenarioService.compare(userId, leftScenarioId, rightScenarioId));
    }
}
