package com.g1_3.cellsure.domain.agent.repository;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import tools.jackson.databind.JsonNode;

/**
 * Agent 실행 요청 대기열(PingPong 계약 C, agent_runs). 알림 중계(NotificationRelayRepository)와 같은 pull 방식이다.
 * SQL은 resources/mapper/agent/AgentRunRepository.xml에 있다.
 */
@Mapper
public interface AgentRunRepository {

    long insert(@Param("row") NewRun row);

    Optional<AgentRunRow> findById(@Param("id") long id);

    Optional<AgentRunRow> findByIdForUpdate(@Param("id") long id);

    /** 요청자의 실행, 최신 순. cursor가 있으면 그 ID보다 오래된 것만. limit이 null이면 끝까지. */
    List<AgentRunRow> findByRequester(@Param("requesterId") long requesterId, @Param("status") String status,
            @Param("cursor") Long cursor, @Param("limit") Integer limit);

    /** 가져갈 실행: PENDING과 잠근 지 오래된 RUNNING 가운데 시도가 남은 것. 다른 실행기가 잠근 행은 건너뛴다. */
    List<Long> lockDue(@Param("staleBefore") OffsetDateTime staleBefore, @Param("maxAttempts") int maxAttempts,
            @Param("limit") int limit);

    /** 잠근 지 오래됐는데 시도를 다 쓴 RUNNING. 다른 실행기가 잠근 행은 건너뛴다. */
    List<Long> lockExhausted(@Param("staleBefore") OffsetDateTime staleBefore, @Param("maxAttempts") int maxAttempts);

    int markRunning(@Param("ids") List<Long> ids, @Param("now") OffsetDateTime now);

    int markExhausted(@Param("ids") List<Long> ids, @Param("errorCode") String errorCode, @Param("now") OffsetDateTime now);

    List<AgentRunRow> findByIds(@Param("ids") List<Long> ids);

    List<HistoryRow> findHistory(@Param("ids") List<Long> ids, @Param("maxTurns") int maxTurns);

    int finish(@Param("id") long id, @Param("status") String status, @Param("replyText") String replyText,
            @Param("proposalIds") String proposalIdsArray, @Param("errorCode") String errorCode,
            @Param("errorMessage") String errorMessage, @Param("now") OffsetDateTime now);

    record HistoryRow(Long runId, String message, String replyText) {
    }

    record NewRun(String kind, long requesterId, Long documentVersionId, Long collectionCycleId, Long parentAgentRunId,
            String message) {
    }

    record AgentRunRow(Long agentRunId, String agentRunKind, String agentRunStatus, Long requesterAppUserId,
            Long documentVersionId, Long collectionCycleId, Long parentAgentRunId, String agentRunMessage,
            String agentRunReplyText, JsonNode agentRunProposalIds, String agentRunErrorCode,
            String agentRunErrorMessage, Integer agentRunAttemptCount, OffsetDateTime agentRunLockedAt,
            OffsetDateTime agentRunCreatedAt, OffsetDateTime agentRunFinishedAt, Integer agentRunRowVersion) {
    }
}
