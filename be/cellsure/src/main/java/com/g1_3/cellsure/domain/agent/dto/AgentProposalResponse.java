package com.g1_3.cellsure.domain.agent.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository.AgentProposalRow;

import tools.jackson.databind.JsonNode;

/** Agent 제안 한 건. 원안·최종본·확정자·결과가 한 행에 있다(감사 기록). */
public record AgentProposalResponse(Long agentProposalId, String agentProposalKind, String agentProposalStatus,
        Long ownerAppUserId, String agentProposalProposedBy, String agentProposalSummary, Long documentVersionId,
        Long collectionCycleId, JsonNode agentProposalPayload, JsonNode agentProposalFinalPayload,
        JsonNode agentProposalResult, OffsetDateTime agentProposalCreatedAt, OffsetDateTime agentProposalDecidedAt,
        Long decidedByAppUserId, Integer agentProposalRowVersion) {

    public static AgentProposalResponse from(AgentProposalRow r) {
        return new AgentProposalResponse(r.agentProposalId(), r.agentProposalKind(), r.agentProposalStatus(),
                r.ownerAppUserId(), r.agentProposalProposedBy(), r.agentProposalSummary(), r.documentVersionId(),
                r.collectionCycleId(), r.agentProposalPayload(), r.agentProposalFinalPayload(), r.agentProposalResult(),
                r.agentProposalCreatedAt(), r.agentProposalDecidedAt(), r.decidedByAppUserId(),
                r.agentProposalRowVersion());
    }
}
