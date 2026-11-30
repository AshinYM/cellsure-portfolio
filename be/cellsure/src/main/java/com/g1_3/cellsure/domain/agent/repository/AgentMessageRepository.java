package com.g1_3.cellsure.domain.agent.repository;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * A2A 대화 기록과 대화방(CELL-216). 대화방은 업무 건 하나(문서 버전 또는 수집 회차)이고, 그 건의 Agent 메시지와 제안이 모인다.
 * SQL은 resources/mapper/agent/AgentMessageRepository.xml에 있다.
 */
@Mapper
public interface AgentMessageRepository {

    long insert(@Param("row") NewMessage row);

    Optional<AgentMessageRow> findById(@Param("id") long id);

    List<AgentMessageRow> findByThread(@Param("versionId") Long versionId, @Param("cycleId") Long cycleId);

    /** 사람이 볼 수 있는 대화방. planner면 모든 버전·회차, 아니면 활성 담당 조직의 버전만. */
    List<ThreadRow> findThreads(@Param("appUserId") long appUserId, @Param("planner") boolean planner);

    Optional<ThreadRow> findThread(@Param("appUserId") long appUserId, @Param("planner") boolean planner,
            @Param("versionId") Long versionId, @Param("cycleId") Long cycleId);

    boolean versionExists(@Param("id") long id);

    boolean cycleExists(@Param("id") long id);

    /** 제안이 있고, 기록하려는 대화방(버전·회차)과 같은 건의 것인지 */
    boolean proposalInThread(@Param("id") long id, @Param("versionId") Long versionId, @Param("cycleId") Long cycleId);

    record NewMessage(Long documentVersionId, Long collectionCycleId, Long agentProposalId, String fromAgent,
            String toAgent, String kind, String text, String a2aTaskId, String recordedBy) {
    }

    record AgentMessageRow(Long agentMessageId, Long documentVersionId, Long collectionCycleId, Long agentProposalId,
            String agentMessageFromAgent, String agentMessageToAgent, String agentMessageKind, String agentMessageText,
            String agentMessageA2aTaskId, String agentMessageRecordedBy, OffsetDateTime agentMessageCreatedAt) {
    }

    record ThreadRow(Long documentVersionId, Long collectionCycleId, String organizationName, String ledgerName,
            Integer documentVersionVersionNo, Integer collectionCyclePlanningYear,
            LocalDate collectionCycleCollectionMonth, String lastText, OffsetDateTime lastAt, Integer pendingCount) {
    }
}
