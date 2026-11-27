package com.g1_3.cellsure.domain.agent.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.agent.dto.AgentRunRequests;
import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse;
import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse.QueueItem;
import com.g1_3.cellsure.domain.agent.service.AgentRunService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

/**
 * Agent 실행 요청(PingPong 계약 C, API-AX-07~11). 요청·조회는 사람 로그인만, 큐·결과 기록은 실행 전용 서비스 키만.
 * 서비스 필터와 SecurityConfig도 막지만 여기서 한 번 더 막는다.
 */
@RestController
@RequestMapping("/api/v1/agent-runs")
public class AgentRunController {

    private final AgentRunService service;

    public AgentRunController(AgentRunService service) {
        this.service = service;
    }

    /** API-AX-07 */
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<AgentRunResponse> create(@RequestBody(required = false) AgentRunRequests.Create request,
            @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(service.create(userId, request));
    }

    /** API-AX-08 */
    @GetMapping
    public ApiResponse<List<AgentRunResponse>> list(@RequestParam(name = "status", required = false) String status,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize, @CurrentUserId Long userId) {
        requirePerson();
        CursorPage<AgentRunResponse> page = service.list(userId, status, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-AX-10. 실행 전용 서비스 키만(사용자 대신 없이) */
    @GetMapping("/queue")
    public ApiResponse<List<QueueItem>> queue(@RequestParam(name = "limit", required = false) Integer limit) {
        requireWorker();
        return ApiResponse.page(service.queue(limit), null);
    }

    /** API-AX-09. 요청자 본인만(FE가 2초 간격으로 부른다) */
    @GetMapping("/{agentRunId}")
    public ApiResponse<AgentRunResponse> get(@PathVariable Long agentRunId, @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(service.get(userId, agentRunId));
    }

    /** API-AX-11. 실행 전용 서비스 키만 */
    @PostMapping("/{agentRunId}/result")
    public ApiResponse<AgentRunResponse> result(@PathVariable Long agentRunId,
            @RequestBody(required = false) AgentRunRequests.Result request) {
        requireWorker();
        return ApiResponse.ok(service.result(agentRunId, request));
    }

    private static void requirePerson() {
        if (ServicePrincipals.current().isPresent()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "Agent 실행 요청은 사람이 로그인해 합니다.");
        }
    }

    private static void requireWorker() {
        ServicePrincipals.agentRunWorker()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "실행 전용 서비스 키로만 부릅니다."));
    }
}
