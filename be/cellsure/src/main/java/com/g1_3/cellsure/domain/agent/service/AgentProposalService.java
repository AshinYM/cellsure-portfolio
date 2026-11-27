package com.g1_3.cellsure.domain.agent.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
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
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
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

    static final Set<String> KINDS = Set.of("SUBMIT_REASON", "REVIEW_DECISION", "AGGREGATE_DECISION");
    static final String AUDIT_TARGET = "AGENT_PROPOSAL";
    static final String AGGREGATE_CLOSE_REASON = "Agent 집계 확정 제안을 확정";

    private final AgentProposalRepository proposals;
    private final ReasonService reasonService;
    private final ReviewRequestService reviewRequestService;
    private final ReviewDecisionService reviewDecisionService;
    private final DocumentVersionRepository documentVersionRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final VersionAccessService versionAccessService;
    private final UserQueryService userQueryService;
    private final AuditEventRepository auditEventRepository;
    private final CycleCloseService cycleCloseService;
    private final NotificationService notificationService;
    private final TransactionTemplate tx;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public AgentProposalService(AgentProposalRepository proposals, ReasonService reasonService,
            ReviewRequestService reviewRequestService, ReviewDecisionService reviewDecisionService,
            DocumentVersionRepository documentVersionRepository, ParsedDataQueryRepository parsedDataQueryRepository,
            VersionAccessService versionAccessService, UserQueryService userQueryService,
            AuditEventRepository auditEventRepository, CycleCloseService cycleCloseService,
            NotificationService notificationService, TransactionTemplate tx, JsonMapper jsonMapper, Clock clock) {
        this.proposals = proposals;
        this.reasonService = reasonService;
        this.reviewRequestService = reviewRequestService;
        this.reviewDecisionService = reviewDecisionService;
        this.documentVersionRepository = documentVersionRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.versionAccessService = versionAccessService;
        this.userQueryService = userQueryService;
        this.auditEventRepository = auditEventRepository;
        this.cycleCloseService = cycleCloseService;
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
        if (blank(request.agentProposalSummary()) || request.agentProposalPayload() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_proposal_summary와 agent_proposal_payload는 필수입니다.");
        }
        JsonNode p = request.agentProposalPayload();
        Long versionId = null;
        Long cycleId = null;
        userQueryService.requireActiveUser(ownerId);
        switch (kind) {
            case "SUBMIT_REASON" -> {
                versionId = requireLong(p, "document_version_id");
                requireText(p, "content");
                if (longs(p, "gap_cell_ids").isEmpty()) {
                    throw new BusinessException(ErrorCode.INVALID_REQUEST, "gap_cell_ids가 필요합니다.");
                }
                versionAccessService.requireVersion(ownerId, versionId);
            }
            case "REVIEW_DECISION" -> {
                versionId = requireLong(p, "document_version_id");
                requireOneOf(p, "decision", Set.of("APPROVE", "REJECT"));
                requireText(p, "content");
                userQueryService.requirePlanner(ownerId);
                versionAccessService.requireVersion(ownerId, versionId);
            }
            default -> {
                cycleId = requireLong(p, "collection_cycle_id");
                requireOneOf(p, "decision", Set.of("CONFIRM", "HOLD"));
                requireText(p, "content");
                userQueryService.requirePlanner(ownerId);
                if (!proposals.cycleExists(cycleId)) {
                    throw new BusinessException(ErrorCode.NOT_FOUND, "수집 회차가 없습니다.");
                }
            }
        }
        // 어느 서비스의 어느 Agent가 만들었는지. 서비스 이름은 인증이 정하므로 요청이 속일 수 없다.
        String proposedBy = service + "/" + (blank(request.agentProposalProposedBy()) ? "agent" : request.agentProposalProposedBy().strip());
        NewProposal row = new NewProposal(kind, ownerId, proposedBy, request.agentProposalSummary().strip(), versionId,
                cycleId, p);
        Long[] id = new Long[1];
        Long documentVersionId = versionId;
        tx.executeWithoutResult(s -> {
            id[0] = proposals.insert(row);
            // 확정할 사람 전원에게 알린다(PingPong 계약 D). 제안과 같은 트랜잭션이라 함께 남거나 함께 사라진다.
            notificationService.requestAgentProposal(id[0], kind, documentVersionId, OffsetDateTime.now(clock));
        });
        return get(ownerId, id[0]);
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
                JsonNode result = execute(row.agentProposalKind(), finalPayload[0], actorId);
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
            if (blank(request.finalContent())) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST, "고친 본문이 비어 있습니다.");
            }
            payload.put("content", request.finalContent());
        }
        return payload;
    }

    /** 기존 서비스를 확정하는 사람의 권한으로 부른다. 같은 트랜잭션이라 중간에 실패하면 모두 되돌린다. */
    JsonNode execute(String kind, JsonNode p, long actorId) {
        ObjectNode out = jsonMapper.createObjectNode();
        switch (kind) {
            case "SUBMIT_REASON" -> {
                long versionId = requireLong(p, "document_version_id");
                ReasonView view = reasonService.create(versionId, actorId,
                        new ReasonRequest(p.get("content").asString(), longs(p, "gap_cell_ids")));
                ReasonRevisionResponse revision = view.revisions().stream()
                        .max(Comparator.comparingInt(ReasonRevisionResponse::reasonRevisionRevisionNo)).orElseThrow();
                // 소명 저장은 버전 행을 바꾸지 않지만, 검토 요청 직전에 현재 row_version을 다시 읽는다(AX 실행기와 같다).
                documentVersionRepository.flush();
                int rowVersion = documentVersionRepository.findById(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND)).getRowVersion();
                ReviewDecisionResponse decision = reviewRequestService.submit(versionId, actorId,
                        new ReviewSubmitRequest(List.of(revision.reasonRevisionId()), rowVersion));
                out.put("gap_reason_id", view.reason().gapReasonId());
                out.put("reason_revision_id", revision.reasonRevisionId());
                out.put("review_event_id", decision.event().reviewEventId());
                out.put("version_status", decision.version().documentVersionWorkflowStatus().name());
            }
            case "REVIEW_DECISION" -> {
                long versionId = requireLong(p, "document_version_id");
                Long parseRunId = parsedDataQueryRepository.findLatestSucceededParseRunId(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.PROCESSING_FAILED, "성공한 파싱 결과가 없습니다."));
                int rowVersion = documentVersionRepository.findById(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND)).getRowVersion();
                ReviewDecisionResponse decision = "APPROVE".equals(p.get("decision").asString())
                        ? reviewDecisionService.approve(versionId, parseRunId, rowVersion, actorId)
                        : reviewDecisionService.reject(versionId, parseRunId, p.get("content").asString(), rowVersion,
                                actorId);
                out.put("review_event_id", decision.event().reviewEventId());
                out.put("version_status", decision.version().documentVersionWorkflowStatus().name());
            }
            default -> {
                userQueryService.requirePlanner(actorId);
                long cycleId = requireLong(p, "collection_cycle_id");
                if ("CONFIRM".equals(p.get("decision").asString())) {
                    // 집계 확정 = 실제 회차 마감(PingPong 계약 B). 이미 마감이면 409 → FAILED 행으로 남는다.
                    CycleResponse closed = cycleCloseService.close(actorId, cycleId, null, AGGREGATE_CLOSE_REASON);
                    out.put("collection_cycle_id", closed.collectionCycleId());
                    out.put("collection_cycle_status", closed.collectionCycleStatus());
                } else {
                    // 보류는 결정만 기록한다. 보류 대상 부서 알림은 AX가 보낸다.
                    out.put("recorded_only", true);
                    out.put("note", "보류 결정을 기록했습니다.");
                }
            }
        }
        return out;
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
        boolean allowed = "SUBMIT_REASON".equals(row.agentProposalKind())
                ? proposals.isDepartmentDecider(row.documentVersionId(), actorId)
                : proposals.isActivePlanner(actorId);
        if (!allowed) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
    }

    private void audit(long actorId, String action, AgentProposalRow row, OffsetDateTime now) {
        auditEventRepository.save(AuditEvent.record(actorId, action, AUDIT_TARGET, String.valueOf(row.agentProposalId()), now));
    }

    private static boolean blank(String s) {
        return s == null || s.isBlank();
    }

    private static long requireLong(JsonNode p, String field) {
        JsonNode v = p.get(field);
        if (v == null || !(v.isNumber() || (v.isString() && v.asString().matches("\\d+")))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
        return v.isNumber() ? v.asLong() : Long.parseLong(v.asString());
    }

    private static void requireText(JsonNode p, String field) {
        JsonNode v = p.get(field);
        if (v == null || !v.isString() || v.asString().isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
    }

    private static void requireOneOf(JsonNode p, String field, Set<String> allowed) {
        JsonNode v = p.get(field);
        if (v == null || !v.isString() || !allowed.contains(v.asString())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "는 " + allowed + " 중 하나입니다.");
        }
    }

    private static List<Long> longs(JsonNode p, String field) {
        List<Long> out = new ArrayList<>();
        JsonNode v = p.get(field);
        if (v != null && v.isArray()) {
            for (JsonNode x : v) {
                out.add(x.isNumber() ? x.asLong() : Long.parseLong(x.asString()));
            }
        }
        return out;
    }
}
