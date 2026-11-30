package com.g1_3.cellsure.domain.agent.dto;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;

import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository.ProposalEventRow;

import tools.jackson.databind.JsonNode;

/**
 * 결정된 Agent 제안 한 건(CELL-200 Q4). AX가 확정 뒤 A2A 후속(제출 → 경영기획, 반려 → 부서 보완, 보류 → 부서)을
 * 보내는 데 필요한 ID·종류·결과만 담는다. 요약·소명 본문·금액은 담지 않는다.
 */
public record AgentProposalEventResponse(Long agentProposalId, String agentProposalKind, String agentProposalStatus,
        Long ownerAppUserId, Long decidedByAppUserId, Long documentVersionId, Long collectionCycleId,
        OffsetDateTime agentProposalDecidedAt, String decision, Long gapReasonId, List<Long> blockerLedgerIds) {

    public static AgentProposalEventResponse from(ProposalEventRow r) {
        return new AgentProposalEventResponse(r.agentProposalId(), r.agentProposalKind(), r.agentProposalStatus(),
                r.ownerAppUserId(), r.decidedByAppUserId(), r.documentVersionId(), r.collectionCycleId(),
                r.agentProposalDecidedAt(), r.decision(), r.gapReasonId(), ledgerIds(r.blockerLedgerIds()));
    }

    /** 집계 결정만 값이 있다. 원장 ID는 숫자·문자열 어느 쪽으로 들어와도 숫자로. */
    private static List<Long> ledgerIds(JsonNode node) {
        if (node == null || !node.isArray()) {
            return null;
        }
        List<Long> ids = new ArrayList<>();
        for (JsonNode id : node) {
            String text = id.asString();
            if (text.matches("[0-9]+")) {
                ids.add(Long.parseLong(text));
            }
        }
        return ids.stream().distinct().sorted().toList();
    }
}
