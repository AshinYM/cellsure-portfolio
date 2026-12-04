package com.g1_3.cellsure.domain.agent.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Set;

import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.agent.dto.AgentProposalEventResponse;
import com.g1_3.cellsure.domain.agent.dto.AgentProposalRequests;
import com.g1_3.cellsure.domain.agent.dto.AgentProposalResponse;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository.AgentProposalRow;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository.NewProposal;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.ProposalRecipient;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * Agent 제안(CELL-200, AX 4장 HITL을 BE로). Agent는 만들기만, 사람은 자기 로그인으로 확정·버리기.
 * 확정은 확정하는 사람의 권한으로 기존 서비스를 부른다. 자기 승인 금지·낙관적 잠금 같은 기존 규칙이 그대로 적용된다.
 * 실행이 업무 규칙으로 실패하면 실행은 되돌리고, 실패와 이유를 같은 행에 남긴다(FAILED). 사람은 다시 제안받는다.
 */
@Service
public class AgentProposalService {

    static final Set<String> KINDS = Set.of(ProposalPayloads.SUBMIT_REASON, ProposalPayloads.REVIEW_DECISION, ProposalPayloads.AGGREGATE_DECISION);
    static final String AUDIT_TARGET = "AGENT_PROPOSAL";

    private final AgentProposalRepository proposals;
    private final AgentProposalExecutor executor;
    private final VersionAccessService versionAccessService;
    private final UserQueryService userQueryService;
    private final AuditEventRepository auditEventRepository;
    private final NotificationService notificationService;
    private final TransactionTemplate tx;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public AgentProposalService(AgentProposalRepository proposals, AgentProposalExecutor executor,
            VersionAccessService versionAccessService, UserQueryService userQueryService,
            AuditEventRepository auditEventRepository,
            NotificationService notificationService, TransactionTemplate tx, JsonMapper jsonMapper, Clock clock) {
        this.proposals = proposals;
        this.executor = executor;
        this.versionAccessService = versionAccessService;
        this.userQueryService = userQueryService;
        this.auditEventRepository = auditEventRepository;
        this.notificationService = notificationService;
        this.tx = tx;
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    // ---- 만들기(서비스) ---------------------------------------------------------

    public AgentProposalResponse create(long ownerId, String service, AgentProposalRequests.Create request) {
        String kind = request.agentProposalKind();
        if (kind == null || !KINDS.contains(kind)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_proposal_kind는 " + KINDS + " 중 하나입니다.");
        }
        if (ProposalPayloads.blank(request.agentProposalSummary()) || request.agentProposalPayload() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_proposal_summary와 agent_proposal_payload는 필수입니다.");
        }
        JsonNode p = request.agentProposalPayload();
        Long versionId = null;
        Long cycleId = null;
        userQueryService.requireActiveUser(ownerId);
        switch (kind) {
            case ProposalPayloads.SUBMIT_REASON -> {
                versionId = ProposalPayloads.requireLong(p, "document_version_id");
                ProposalPayloads.requireText(p, "content");
                if (ProposalPayloads.longs(p, "gap_cell_ids").isEmpty()) {
                    throw new BusinessException(ErrorCode.INVALID_REQUEST, "gap_cell_ids가 필요합니다.");
                }
                versionAccessService.requireVersion(ownerId, versionId);
            }
            case ProposalPayloads.REVIEW_DECISION -> {
                versionId = ProposalPayloads.requireLong(p, "document_version_id");
                ProposalPayloads.requireOneOf(p, "decision", Set.of(ProposalPayloads.APPROVE, ProposalPayloads.REJECT));
                ProposalPayloads.requireText(p, "content");
                userQueryService.requirePlanner(ownerId);
                versionAccessService.requireVersion(ownerId, versionId);
            }
            default -> {
                cycleId = ProposalPayloads.requireLong(p, "collection_cycle_id");
                ProposalPayloads.requireOneOf(p, "decision", Set.of(ProposalPayloads.CONFIRM, ProposalPayloads.HOLD));
                ProposalPayloads.requireText(p, "content");
                userQueryService.requirePlanner(ownerId);
                if (!proposals.cycleExists(cycleId)) {
                    throw new BusinessException(ErrorCode.NOT_FOUND, "수집 회차가 없습니다.");
                }
            }
        }
        // 어느 서비스의 어느 Agent가 만들었는지. 서비스 이름은 인증이 정하므로 요청이 속일 수 없다.
        String proposedBy = service + "/" + (ProposalPayloads.blank(request.agentProposalProposedBy()) ? "agent" : request.agentProposalProposedBy().strip());
        NewProposal row = new NewProposal(kind, ownerId, proposedBy, request.agentProposalSummary().strip(), versionId,
                cycleId, p);
        return get(ownerId, insertAndNotify(row, kind, versionId));
    }

    /** 확정할 사람 전원에게 알린다(PingPong 계약 D). 제안과 같은 트랜잭션이라 함께 남거나 함께 사라진다. */
    private Long insertAndNotify(NewProposal row, String kind, Long documentVersionId) {
        return tx.execute(s -> {
            Long id = proposals.insert(row);
            List<ProposalRecipient> deciders = proposals.findDeciders(kind, documentVersionId).stream()
                    .map(d -> new ProposalRecipient(d.appUserId(), d.organizationMemberId())).toList();
            notificationService.requestAgentProposal(id, documentVersionId, deciders, OffsetDateTime.now(clock));
            return id;
        });
    }

    // ---- 조회 -------------------------------------------------------------------

    static final String SCOPE_MINE = "mine";
    static final String SCOPE_TEAM = "team";

    /** scope=mine(기본): Agent가 나에게 보낸 제안. scope=team: 내가 확정할 수 있는 제안 전체(PingPong 계약 A). */
    public List<AgentProposalResponse> list(long actorId, String status, String scope) {
        String resolved = scope == null ? SCOPE_MINE : scope;
        List<AgentProposalRow> rows = switch (resolved) {
            case SCOPE_MINE -> proposals.findByOwner(actorId, status);
            case SCOPE_TEAM -> proposals.findDecidable(actorId, status);
            default -> throw new BusinessException(ErrorCode.INVALID_REQUEST, "scope는 mine 또는 team입니다.");
        };
        return rows.stream().map(AgentProposalResponse::from).toList();
    }

    static final int EVENTS_DEFAULT_LIMIT = 100;
    static final int EVENTS_MAX_LIMIT = 500;

    /**
     * 확정 이벤트(CELL-200 Q4): 결정된 제안을 결정 시각 순으로. 서비스(AX)가 사용자 대신 없이 읽는다.
     * decided_after보다 늦게 결정된 것만(같은 시각은 빼므로 AX는 마지막 시각을 조금 겹쳐 묻고 ID로 거른다).
     */
    public List<AgentProposalEventResponse> events(OffsetDateTime decidedAfter, Integer limit) {
        int size = limit == null ? EVENTS_DEFAULT_LIMIT : limit;
        if (size < 1 || size > EVENTS_MAX_LIMIT) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "limit는 1~" + EVENTS_MAX_LIMIT + "입니다.");
        }
        return proposals.findDecidedAfter(decidedAfter, size).stream().map(AgentProposalEventResponse::from).toList();
    }

    public AgentProposalResponse get(long actorId, long id) {
        AgentProposalRow row = proposals.findById(id).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        requireDecider(row, actorId);
        return AgentProposalResponse.from(row);
    }

    // ---- 확정·버리기(사람) ------------------------------------------------------

    public AgentProposalResponse discard(long actorId, long id, AgentProposalRequests.Discard request) {
        tx.executeWithoutResult(s -> {
            AgentProposalRow row = lockOpen(actorId, id, request == null ? null : request.agentProposalRowVersion());
            OffsetDateTime now = OffsetDateTime.now(clock);
            proposals.decide(id, "DISCARDED", actorId, null, null, now);
            audit(actorId, "AGENT_PROPOSAL_DISCARDED", row, now);
        });
        return get(actorId, id);
    }

    public AgentProposalResponse confirm(long actorId, long id, AgentProposalRequests.Confirm request) {
        Integer rowVersion = request == null ? null : request.agentProposalRowVersion();
        JsonNode[] finalPayload = new JsonNode[1];
        try {
            tx.executeWithoutResult(s -> {
                AgentProposalRow row = lockOpen(actorId, id, rowVersion);
                finalPayload[0] = finalPayload(row, request);
                JsonNode result = executor.execute(row.agentProposalKind(), finalPayload[0], actorId);
                OffsetDateTime now = OffsetDateTime.now(clock);
                proposals.decide(id, "CONFIRMED", actorId, finalPayload[0], result, now);
                audit(actorId, "AGENT_PROPOSAL_CONFIRMED", row, now);
            });
        } catch (BusinessException e) {
            if (finalPayload[0] == null) {
                throw e;   // 확정할 수 없는 제안(없음·남의 것·이미 처리·row_version 충돌)은 실패로 남기지 않는다
            }
            // 실행이 업무 규칙으로 실패했다. 실행은 되돌려졌고, 실패와 이유를 남긴다(AX pending의 FAILED와 같다).
            ObjectNode error = jsonMapper.createObjectNode();
            error.put("error", e.getErrorCode().name());
            error.put("message", e.getMessage());
            tx.executeWithoutResult(s -> {
                AgentProposalRow row = lockOpen(actorId, id, null);
                OffsetDateTime now = OffsetDateTime.now(clock);
                proposals.decide(id, "FAILED", actorId, finalPayload[0], error, now);
                audit(actorId, "AGENT_PROPOSAL_FAILED", row, now);
            });
        }
        return get(actorId, id);
    }

    private JsonNode finalPayload(AgentProposalRow row, AgentProposalRequests.Confirm request) {
        ObjectNode payload = (ObjectNode) row.agentProposalPayload().deepCopy();
        if (request != null && request.finalContent() != null) {
            if (ProposalPayloads.blank(request.finalContent())) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST, "고친 본문이 비어 있습니다.");
            }
            payload.put("content", request.finalContent());
        }
        return payload;
    }

    // ---- 공통 ---------------------------------------------------------------

    private AgentProposalRow lockOpen(long actorId, long id, Integer requestedRowVersion) {
        AgentProposalRow row = proposals.findByIdForUpdate(id).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        requireDecider(row, actorId);
        if (!"PENDING".equals(row.agentProposalStatus())) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 처리된 제안입니다(" + row.agentProposalStatus() + ").");
        }
        if (requestedRowVersion != null) {
            RowVersions.verify(requestedRowVersion, row.agentProposalRowVersion());
        }
        return row;
    }

    /**
     * 조회·확정·버리기는 확정할 수 있는 사람만(PingPong 계약 A, 정·부 2인). 부서 제안은 그 버전 원장 조직의 활성 PRIMARY·BACKUP,
     * 기획 제안은 활성 경영기획. owner는 Agent가 처음 보낸 사람(감사)일 뿐 판정에 쓰지 않는다.
     * 권한이 없으면 있다는 것도 알리지 않는다(404).
     */
    private void requireDecider(AgentProposalRow row, long actorId) {
        boolean allowed = ProposalPayloads.SUBMIT_REASON.equals(row.agentProposalKind())
                ? proposals.isDepartmentDecider(row.documentVersionId(), actorId)
                : proposals.isActivePlanner(actorId);
        if (!allowed) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
    }

    private void audit(long actorId, String action, AgentProposalRow row, OffsetDateTime now) {
        auditEventRepository.save(AuditEvent.record(actorId, action, AUDIT_TARGET, String.valueOf(row.agentProposalId()), now));
    }
}
