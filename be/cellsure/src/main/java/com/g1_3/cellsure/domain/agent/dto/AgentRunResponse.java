package com.g1_3.cellsure.domain.agent.dto;

import java.time.OffsetDateTime;
import java.util.List;

import com.g1_3.cellsure.domain.agent.repository.AgentRunRepository.AgentRunRow;

/** OpenAPI AgentRun(PingPong 계약 C). 요청자 본인에게만 보인다. agent_proposal_ids는 그 실행에서 만든 제안이다. */
public record AgentRunResponse(Long agentRunId, String agentRunKind, String agentRunStatus, Long requesterAppUserId,
        Long documentVersionId, Long collectionCycleId, Long parentAgentRunId, String agentRunMessage,
        String agentRunReplyText, List<Long> agentProposalIds, String agentRunErrorCode, String agentRunErrorMessage,
        int agentRunAttemptCount, OffsetDateTime agentRunCreatedAt, OffsetDateTime agentRunFinishedAt,
        int agentRunRowVersion) {

    public AgentRunResponse {
        agentProposalIds = List.copyOf(agentProposalIds);
    }

    public static AgentRunResponse from(AgentRunRow row) {
        return new AgentRunResponse(row.agentRunId(), row.agentRunKind(), row.agentRunStatus(),
                row.requesterAppUserId(), row.documentVersionId(), row.collectionCycleId(), row.parentAgentRunId(),
                row.agentRunMessage(), row.agentRunReplyText(), proposalIds(row), row.agentRunErrorCode(),
                row.agentRunErrorMessage(), row.agentRunAttemptCount(), row.agentRunCreatedAt(),
                row.agentRunFinishedAt(), row.agentRunRowVersion());
    }

    /** bigint[]는 JSON 배열 문자열로 읽는다(array_to_json). */
    private static List<Long> proposalIds(AgentRunRow row) {
        return row.agentRunProposalIds() == null ? List.of()
                : row.agentRunProposalIds().valueStream().map(n -> n.asLong()).toList();
    }

    /** API-AX-10 큐 항목. AX가 실행에 필요한 최소값만 준다(답변·오류·감사 정보 없음). */
    public record QueueItem(Long agentRunId, String agentRunKind, Long requesterAppUserId, Long documentVersionId,
            Long collectionCycleId, String message, Long parentAgentRunId, int attemptCount) {

        public static QueueItem from(AgentRunRow row) {
            return new QueueItem(row.agentRunId(), row.agentRunKind(), row.requesterAppUserId(),
                    row.documentVersionId(), row.collectionCycleId(), row.agentRunMessage(), row.parentAgentRunId(),
                    row.agentRunAttemptCount());
        }
    }
}
