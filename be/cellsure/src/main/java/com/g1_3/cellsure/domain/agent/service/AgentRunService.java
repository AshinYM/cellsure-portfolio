package com.g1_3.cellsure.domain.agent.service;

import java.time.Clock;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.agent.dto.AgentRunRequests;
import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse;
import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse.HistoryTurn;
import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse.QueueItem;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository;
import com.g1_3.cellsure.domain.agent.repository.AgentRunRepository;
import com.g1_3.cellsure.domain.agent.repository.AgentRunRepository.AgentRunRow;
import com.g1_3.cellsure.domain.agent.repository.AgentRunRepository.HistoryRow;
import com.g1_3.cellsure.domain.agent.repository.AgentRunRepository.NewRun;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

/**
 * Agent 실행 요청 대기열(PingPong 계약 C, API-AX-07~11). UI-16의 대화형 소명 작성·집계 검토를 사람이 요청하면
 * AX 실행기가 실행 전용 서비스 키로 가져가(pull) 요청자 대리로 기존 조회 API를 부르고, 결과를 적는다.
 * 알림 중계(API-NT-04·05)와 같은 원리라 AX가 멈춰도 요청이 사라지지 않는다.
 * 감사에는 ID만 남긴다. 요청 본문·답변은 감사에 넣지 않는다.
 */
@Service
public class AgentRunService {

    static final Set<String> KINDS = Set.of("DRAFT_REASON", "REVISE_REASON", "REVIEW_REASONS", "REVIEW_AGGREGATE", "ASK");
    static final Set<String> RESULT_STATUSES = Set.of("SUCCEEDED", "FAILED");
    static final int MAX_MESSAGE_LENGTH = 2000;
    /** 잠금 만료 재배정을 포함한 시도 한도. 넘으면 FAILED(MAX_ATTEMPTS). */
    static final int MAX_ATTEMPTS = 3;
    static final int MAX_HISTORY_TURNS = 6;
    static final Duration LOCK_TIMEOUT = Duration.ofMinutes(5);
    static final int QUEUE_DEFAULT_LIMIT = 10;
    static final int QUEUE_MAX_LIMIT = 50;
    static final String MAX_ATTEMPTS_CODE = "MAX_ATTEMPTS";
    static final String AUDIT_TARGET = "AGENT_RUN";

    private final AgentRunRepository runs;
    private final AgentProposalRepository proposals;
    private final UserQueryService userQueryService;
    private final VersionAccessService versionAccessService;
    private final CycleLockGuard cycleLockGuard;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;

    public AgentRunService(AgentRunRepository runs, AgentProposalRepository proposals, UserQueryService userQueryService,
            VersionAccessService versionAccessService, CycleLockGuard cycleLockGuard,
            AuditEventRepository auditEventRepository, Clock clock) {
        this.runs = runs;
        this.proposals = proposals;
        this.userQueryService = userQueryService;
        this.versionAccessService = versionAccessService;
        this.cycleLockGuard = cycleLockGuard;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
    }

    // ---- 사람: 요청·조회 ---------------------------------------------------------

    /** API-AX-07 */
    @Transactional
    public AgentRunResponse create(long actorId, AgentRunRequests.Create request) {
        userQueryService.requireActiveUser(actorId);
        String kind = requireKind(request);
        String message = requireMessage(request.message());
        requireTarget(actorId, kind, request.documentVersionId(), request.collectionCycleId());
        if (request.parentAgentRunId() != null) {
            requireOwnRun(actorId, request.parentAgentRunId());   // 남의 대화에 이어 붙이지 않는다
        }
        long id = runs.insert(new NewRun(kind, actorId, request.documentVersionId(), request.collectionCycleId(),
                request.parentAgentRunId(), message));
        audit(actorId, "AGENT_RUN_REQUESTED", id);
        return AgentRunResponse.from(runs.findById(id).orElseThrow());
    }

    /** API-AX-08. 내 요청, 최신 순 */
    @Transactional(readOnly = true)
    public CursorPage<AgentRunResponse> list(long actorId, String status, Long cursor, Integer pageSize) {
        CursorPage.fetchLimit(pageSize);
        List<AgentRunRow> fetched = runs.findByRequester(actorId, status, cursor, pageSize == null ? null : pageSize + 1);
        return CursorPage.of(fetched, pageSize, AgentRunRow::agentRunId).map(
                rows -> rows.stream().map(AgentRunResponse::from).toList());
    }

    /** API-AX-09. 요청자 본인만(남의 것은 있다는 것도 알리지 않는다) */
    @Transactional(readOnly = true)
    public AgentRunResponse get(long actorId, long agentRunId) {
        return AgentRunResponse.from(requireOwnRun(actorId, agentRunId));
    }

    // ---- 실행기: 큐·결과 ---------------------------------------------------------

    /**
     * API-AX-10. PENDING과 잠근 지 5분 넘은 RUNNING을 RUNNING으로 잠그며 가져간다(시도 +1).
     * 다른 실행기가 잠근 행은 건너뛰므로(SKIP LOCKED) 동시에 불러도 같은 행을 두 번 주지 않는다.
     * 시도를 다 쓴 채 잠금이 만료된 실행은 FAILED(MAX_ATTEMPTS)로 끝낸다.
     */
    @Transactional
    public List<QueueItem> queue(Integer limit) {
        int size = limit == null ? QUEUE_DEFAULT_LIMIT : limit;
        if (size < 1 || size > QUEUE_MAX_LIMIT) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "limit는 1~" + QUEUE_MAX_LIMIT + "입니다.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        OffsetDateTime staleBefore = now.minus(LOCK_TIMEOUT);
        List<Long> exhausted = runs.lockExhausted(staleBefore, MAX_ATTEMPTS);
        if (!exhausted.isEmpty()) {
            runs.markExhausted(exhausted, MAX_ATTEMPTS_CODE, now);
            exhausted.forEach(id -> audit(null, "AGENT_RUN_EXHAUSTED", id));
        }
        List<Long> due = runs.lockDue(staleBefore, MAX_ATTEMPTS, size);
        if (due.isEmpty()) {
            return List.of();
        }
        runs.markRunning(due, now);
        Map<Long, List<HistoryTurn>> history = runs.findHistory(due, MAX_HISTORY_TURNS).stream()
                .collect(Collectors.groupingBy(HistoryRow::runId,
                        Collectors.mapping(row -> new HistoryTurn(row.message(), row.replyText()), Collectors.toList())));
        return runs.findByIds(due).stream()
                .map(row -> QueueItem.from(row, history.getOrDefault(row.agentRunId(), List.of())))
                .toList();
    }

    /** API-AX-11. 가져간(RUNNING) 실행에만 한 번 적는다. 끝난 실행에 다시 보내면 409. */
    @Transactional
    public AgentRunResponse result(long agentRunId, AgentRunRequests.Result request) {
        String status = request == null ? null : request.status();
        if (status == null || !RESULT_STATUSES.contains(status)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "status는 " + RESULT_STATUSES + " 중 하나입니다.");
        }
        AgentRunRow row = runs.findByIdForUpdate(agentRunId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!"RUNNING".equals(row.agentRunStatus())) {
            throw new BusinessException(ErrorCode.CONFLICT, "실행 중인 요청이 아닙니다(" + row.agentRunStatus() + ").");
        }
        Integer attempt = request.attemptCount();
        if (attempt == null || attempt < 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "attempt_count는 큐에서 받은 시도 번호를 적어 주세요.");
        }
        if (!attempt.equals(row.agentRunAttemptCount())) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 다른 실행기에게 재배정됐습니다.");
        }
        runs.finish(agentRunId, status, request.replyText(), proposalIdsArray(request.agentProposalIds()),
                request.errorCode(), request.errorMessage(), OffsetDateTime.now(clock));
        audit(null, "AGENT_RUN_FINISHED", agentRunId);
        return AgentRunResponse.from(runs.findById(agentRunId).orElseThrow());
    }

    // ---- 확인 ---------------------------------------------------------------------

    /**
     * 종류마다 대상과 역할(PingPong 계약 C). 소명 작성·수정은 그 버전 조직의 활성 PRIMARY·BACKUP(아니면 404),
     * 소명·집계 검토는 경영기획. 마감된 회차의 대상이면 ASK를 빼고 409 CYCLE_CLOSED.
     */
    private void requireTarget(long actorId, String kind, Long versionId, Long cycleId) {
        switch (kind) {
            case "DRAFT_REASON", "REVISE_REASON" -> {
                long version = requireId(versionId, "document_version_id");
                if (!proposals.isDepartmentDecider(version, actorId)) {
                    throw new BusinessException(ErrorCode.NOT_FOUND);
                }
                cycleLockGuard.requireOpenForVersion(version);
            }
            case "REVIEW_REASONS" -> {
                long version = requireId(versionId, "document_version_id");
                userQueryService.requirePlanner(actorId);
                versionAccessService.requireVersion(actorId, version);
                cycleLockGuard.requireOpenForVersion(version);
            }
            case "REVIEW_AGGREGATE" -> {
                long cycle = requireId(cycleId, "collection_cycle_id");
                userQueryService.requirePlanner(actorId);
                requireCycle(cycle);
                cycleLockGuard.requireOpen(cycle);
            }
            default -> {   // ASK: 대상은 고르지 않아도 된다. 고르면 볼 수 있는 것이어야 한다.
                if (versionId != null) {
                    versionAccessService.requireVersion(actorId, versionId);
                }
                if (cycleId != null) {
                    requireCycle(cycleId);
                }
            }
        }
    }

    private AgentRunRow requireOwnRun(long actorId, long agentRunId) {
        return runs.findById(agentRunId).filter(run -> run.requesterAppUserId() == actorId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }

    private void requireCycle(long cycleId) {
        if (!proposals.cycleExists(cycleId)) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "수집 회차가 없습니다.");
        }
    }

    private static String requireKind(AgentRunRequests.Create request) {
        if (request == null || request.agentRunKind() == null || !KINDS.contains(request.agentRunKind())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_run_kind는 " + KINDS + " 중 하나입니다.");
        }
        return request.agentRunKind();
    }

    /** 1~2000자. 이모지도 한 글자로 센다(DB char_length와 같다). */
    private static String requireMessage(String message) {
        if (message == null || message.isBlank()
                || message.codePointCount(0, message.length()) > MAX_MESSAGE_LENGTH) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "message는 1~" + MAX_MESSAGE_LENGTH + "자입니다.");
        }
        return message;
    }

    private static long requireId(Long id, String field) {
        if (id == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
        return id;
    }

    /** PostgreSQL 배열 문자열 {1,2}. 값이 없으면 빈 배열이다. */
    private static String proposalIdsArray(List<Long> ids) {
        if (ids == null) {
            return "{}";
        }
        if (ids.stream().anyMatch(id -> id == null || id < 1)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_proposal_ids에는 제안 ID만 넣습니다.");
        }
        return ids.stream().map(String::valueOf).collect(Collectors.joining(",", "{", "}"));
    }

    private void audit(Long actorId, String action, long agentRunId) {
        auditEventRepository.save(AuditEvent.record(actorId, action, AUDIT_TARGET, String.valueOf(agentRunId),
                OffsetDateTime.now(clock)));
    }
}
