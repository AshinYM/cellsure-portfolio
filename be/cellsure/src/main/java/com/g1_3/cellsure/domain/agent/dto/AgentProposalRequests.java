package com.g1_3.cellsure.domain.agent.dto;

import tools.jackson.databind.JsonNode;

/** Agent 제안 API 요청(CELL-200). */
public final class AgentProposalRequests {

    private AgentProposalRequests() {
    }

    /** 만들기(서비스만). owner는 대리 사용자로 정해지며 요청으로 바꿀 수 없다. */
    public record Create(String agentProposalKind, String agentProposalSummary, String agentProposalProposedBy,
            JsonNode agentProposalPayload) {
    }

    /** 확정(사람만). final_content가 있으면 본문을 고쳐 확정한다. row_version은 화면이 읽은 값이다. */
    public record Confirm(String finalContent, Integer agentProposalRowVersion) {
    }

    /** 버리기(사람만) */
    public record Discard(Integer agentProposalRowVersion) {
    }
}
