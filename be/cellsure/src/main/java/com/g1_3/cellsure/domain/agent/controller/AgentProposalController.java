package com.g1_3.cellsure.domain.agent.controller;

import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.agent.dto.AgentProposalEventResponse;
import com.g1_3.cellsure.domain.agent.dto.AgentProposalRequests;
import com.g1_3.cellsure.domain.agent.dto.AgentProposalResponse;
import com.g1_3.cellsure.domain.agent.service.AgentProposalService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

/**
 * Agent 제안 확인(CELL-200). 만들기는 서비스(AX)만, 확정·버리기는 사람 로그인만.
 * 조회·확정·버리기는 확정할 수 있는 사람(부서 제안은 조직 정·부, 기획 제안은 경영기획, PingPong 계약 A).
 * 서비스 대리 인증은 이 컨트롤러의 만들기(POST /agent-proposals) 하나만 쓰기를 허용한다(ServiceDelegationFilter).
 * 확정 이벤트(GET /agent-proposals/events)는 서비스가 사용자 대신 없이 읽는다(CELL-200 Q4).
 */
@RestController
@RequestMapping("/api/v1/agent-proposals")
public class AgentProposalController {

    private final AgentProposalService service;

    public AgentProposalController(AgentProposalService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<AgentProposalResponse> create(@RequestBody AgentProposalRequests.Create request,
            @CurrentUserId Long userId) {
        String serviceName = ServicePrincipals.current()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "Agent 제안은 서비스(AX)만 만들 수 있습니다."));
        return ApiResponse.ok(service.create(userId, serviceName, request));
    }

    @GetMapping
    public ApiResponse<List<AgentProposalResponse>> list(@RequestParam(name = "status", required = false) String status,
            @RequestParam(name = "scope", required = false) String scope, @CurrentUserId Long userId) {
        return ApiResponse.page(service.list(userId, status, scope), null);
    }

    /** 확정 이벤트(CELL-200 Q4). 서비스 키만(사용자 대신 없이). 내용 없이 ID·종류·결과만. */
    @GetMapping("/events")
    public ApiResponse<List<AgentProposalEventResponse>> events(
            @RequestParam(name = "decided_after", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime decidedAfter,
            @RequestParam(name = "limit", required = false) Integer limit) {
        ServicePrincipals.proposalEventReader()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "확정 이벤트는 서비스 키로만 읽습니다."));
        return ApiResponse.page(service.events(decidedAfter, limit), null);
    }

    @GetMapping("/{agentProposalId}")
    public ApiResponse<AgentProposalResponse> get(@PathVariable Long agentProposalId, @CurrentUserId Long userId) {
        return ApiResponse.ok(service.get(userId, agentProposalId));
    }

    @PostMapping("/{agentProposalId}/confirm")
    public ApiResponse<AgentProposalResponse> confirm(@PathVariable Long agentProposalId,
            @RequestBody(required = false) AgentProposalRequests.Confirm request, @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(service.confirm(userId, agentProposalId, request));
    }

    @PostMapping("/{agentProposalId}/discard")
    public ApiResponse<AgentProposalResponse> discard(@PathVariable Long agentProposalId,
            @RequestBody(required = false) AgentProposalRequests.Discard request, @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(service.discard(userId, agentProposalId, request));
    }

    /** 확정은 사람이 자기 로그인으로만(AX 4장). 서비스 필터도 막지만 여기서 한 번 더 막는다. */
    private static void requirePerson() {
        if (ServicePrincipals.current().isPresent()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "Agent 제안은 사람이 로그인해 확정합니다.");
        }
    }
}
