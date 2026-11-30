package com.g1_3.cellsure.domain.agent.dto;

import java.util.List;

/** Agent 실행 요청(PingPong 계약 C) 요청 본문들 */
public final class AgentRunRequests {

    private AgentRunRequests() {
    }

    /** API-AX-07. 종류마다 필요한 대상이 다르다(AgentRunService). */
    public record Create(String agentRunKind, Long documentVersionId, Long collectionCycleId, String message,
            Long parentAgentRunId) {
    }

    /** API-AX-11. 실행기가 결과를 적는다. status는 SUCCEEDED 또는 FAILED. */
    public record Result(String status, Integer attemptCount, String replyText, List<Long> agentProposalIds, String errorCode,
            String errorMessage) {
    }
}
