package com.g1_3.cellsure.domain.agent.repository;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import tools.jackson.databind.JsonNode;

/**
 * Agent 제안 저장(CELL-200). jsonb 칸이 있어 MyBatis로 쓴다.
 * SQL은 resources/mapper/agent/AgentProposalRepository.xml에 있다.
 */
@Mapper
public interface AgentProposalRepository {

    long insert(@Param("row") NewProposal row);

    Optional<AgentProposalRow> findById(@Param("id") long id);

    /** 확정·버리기는 행을 잠그고 한다. 같은 제안을 두 사람이(또는 두 번) 동시에 확정하지 못하게. */
    Optional<AgentProposalRow> findByIdForUpdate(@Param("id") long id);

    boolean cycleExists(@Param("cycleId") long cycleId);

    List<AgentProposalRow> findByOwner(@Param("ownerId") long ownerId, @Param("status") String status);

    /**
     * 내가 확정할 수 있는 제안(PingPong 계약 A, scope=team): 부서 제안은 그 버전 원장 조직의 활성 PRIMARY·BACKUP,
     * 기획 제안은 활성 경영기획. 판정 기준은 isDepartmentDecider·isActivePlanner와 같다.
     */
    List<AgentProposalRow> findDecidable(@Param("actorId") long actorId, @Param("status") String status);

    /** 활성 사용자이고 그 버전 원장 조직에 활성 배정(PRIMARY·BACKUP)됐는지 */
    boolean isDepartmentDecider(@Param("documentVersionId") long documentVersionId, @Param("actorId") long actorId);

    /** 활성 경영기획인지(UserQueryService.requirePlanner와 같은 기준) */
    boolean isActivePlanner(@Param("actorId") long actorId);

    /** 이 제안을 확정할 수 있는 사람 전원(알림 수신자, PingPong 계약 D). 판정 기준은 isDepartmentDecider·isActivePlanner와 같다. */
    List<Decider> findDeciders(@Param("kind") String kind, @Param("documentVersionId") Long documentVersionId);

    /** 부서 확정자는 조직 배정 ID도 있다. 경영기획은 없다. */
    record Decider(Long appUserId, Long organizationMemberId) {
    }

    int decide(@Param("id") long id, @Param("status") String status, @Param("decidedBy") long decidedBy,
            @Param("finalPayload") JsonNode finalPayload, @Param("result") JsonNode result,
            @Param("decidedAt") OffsetDateTime decidedAt);

    /** 결정된 제안을 (결정 시각, ID) 순으로. after가 없으면 처음부터. 확정 이벤트 조회(CELL-200 Q4). */
    List<ProposalEventRow> findDecidedAfter(@Param("after") OffsetDateTime after, @Param("limit") int limit);

    record ProposalEventRow(Long agentProposalId, String agentProposalKind, String agentProposalStatus,
            Long ownerAppUserId, Long decidedByAppUserId, Long documentVersionId, Long collectionCycleId,
            OffsetDateTime agentProposalDecidedAt, String decision, Long gapReasonId, JsonNode blockerLedgerIds) {
    }

    record NewProposal(String kind, long ownerId, String proposedBy, String summary, Long documentVersionId,
            Long collectionCycleId, JsonNode payload) {
    }

    record AgentProposalRow(Long agentProposalId, String agentProposalKind, String agentProposalStatus,
            Long ownerAppUserId, String agentProposalProposedBy, String agentProposalSummary, Long documentVersionId,
            Long collectionCycleId, JsonNode agentProposalPayload, JsonNode agentProposalFinalPayload,
            JsonNode agentProposalResult, OffsetDateTime agentProposalCreatedAt, OffsetDateTime agentProposalDecidedAt,
            Long decidedByAppUserId, Integer agentProposalRowVersion) {
    }
}
