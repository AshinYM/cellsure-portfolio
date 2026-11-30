package com.g1_3.cellsure.domain.agent.dto;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

import com.g1_3.cellsure.domain.agent.repository.AgentMessageRepository.AgentMessageRow;
import com.g1_3.cellsure.domain.agent.repository.AgentMessageRepository.ThreadRow;

/** A2A 대화 기록과 대화방(API-AX-12~14, CELL-216). */
public final class AgentMessageDtos {

    private AgentMessageDtos() {
    }

    /** AX가 A2A 메시지를 보낼 때 남긴다. 문서 버전과 수집 회차 중 하나만. */
    public record Create(Long documentVersionId, Long collectionCycleId, Long agentProposalId, String fromAgent,
            String toAgent, String messageKind, String messageText, String a2aTaskId) {
    }

    public record Message(Long agentMessageId, Long documentVersionId, Long collectionCycleId, Long agentProposalId,
            String agentMessageFromAgent, String agentMessageToAgent, String agentMessageKind, String agentMessageText,
            String agentMessageA2aTaskId, OffsetDateTime agentMessageCreatedAt) {

        public static Message from(AgentMessageRow row) {
            return new Message(row.agentMessageId(), row.documentVersionId(), row.collectionCycleId(),
                    row.agentProposalId(), row.agentMessageFromAgent(), row.agentMessageToAgent(),
                    row.agentMessageKind(), row.agentMessageText(), row.agentMessageA2aTaskId(),
                    row.agentMessageCreatedAt());
        }
    }

    /** 대화방 한 줄. thread_kind는 VERSION 또는 CYCLE. pending_count는 내가 확정할 수 있는 확인 대기 수 */
    public record Thread(String threadKind, Long documentVersionId, Long collectionCycleId, String organizationName,
            String ledgerName, Integer documentVersionVersionNo, Integer collectionCyclePlanningYear,
            LocalDate collectionCycleCollectionMonth, String lastText, OffsetDateTime lastAt, int pendingCount) {

        public static Thread from(ThreadRow row) {
            return new Thread(row.documentVersionId() != null ? "VERSION" : "CYCLE", row.documentVersionId(),
                    row.collectionCycleId(), row.organizationName(), row.ledgerName(), row.documentVersionVersionNo(),
                    row.collectionCyclePlanningYear(), row.collectionCycleCollectionMonth(), row.lastText(), row.lastAt(),
                    row.pendingCount() == null ? 0 : row.pendingCount());
        }
    }

    /** 대화방 하나: 메시지(시간순)와 내가 확정할 수 있는 이 건의 제안(모든 상태) */
    public record ThreadDetail(Thread thread, List<Message> messages, List<AgentProposalResponse> proposals) {
    }
}
