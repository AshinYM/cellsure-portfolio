package com.g1_3.cellsure.domain.agent.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.agent.dto.AgentMessageDtos;
import com.g1_3.cellsure.domain.agent.service.AgentMessageService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

/**
 * A2A 대화 기록(API-AX-12, 서비스 키만)과 대화방 읽기(API-AX-13·14, 사람 로그인·앱 로그인). CELL-216.
 */
@RestController
@RequestMapping("/api/v1")
public class AgentMessageController {

    private final AgentMessageService service;

    public AgentMessageController(AgentMessageService service) {
        this.service = service;
    }

    /** API-AX-12. AX가 A2A 메시지를 보낼 때 남긴다. 사용자 대신 없이 서비스 키로만 */
    @PostMapping("/agent-messages")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<AgentMessageDtos.Message> record(@RequestBody(required = false) AgentMessageDtos.Create request) {
        String serviceName = ServicePrincipals.agentMessageWriter()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "A2A 대화는 서비스(AX)만 기록합니다."));
        return ApiResponse.ok(service.record(serviceName, request));
    }

    /** API-AX-13. 내가 볼 수 있는 대화방. 확인할 것이 있는 방이 먼저 */
    @GetMapping("/agent-threads")
    public ApiResponse<List<AgentMessageDtos.Thread>> threads(@CurrentUserId Long userId) {
        return ApiResponse.page(service.threads(userId), null);
    }

    /** API-AX-14. 대화방 하나(kind는 version 또는 cycle). 메시지와 내가 확정할 수 있는 이 건의 제안 */
    @GetMapping("/agent-threads/{kind}/{id}")
    public ApiResponse<AgentMessageDtos.ThreadDetail> thread(@PathVariable String kind, @PathVariable Long id,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(service.thread(userId, kind, id));
    }
}
