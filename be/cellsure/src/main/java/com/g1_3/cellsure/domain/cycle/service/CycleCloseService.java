package com.g1_3.cellsure.domain.cycle.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Map;
import java.util.Optional;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleCloseRequest;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleCloseRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/**
 * 회차 마감·재개(API-SY-05·06, PingPong 계약 B, 11/27 PM: 집계 확정 = 실제 회차 마감·잠금).
 * 경영기획만 한다. 마감하면 그 회차의 쓰기가 막힌다(CycleLockGuard). 읽기는 그대로다.
 * AGGREGATE_DECISION 제안을 CONFIRM으로 확정하면 확정하는 사람의 권한으로 마감을 실행한다(AgentProposalService).
 * 12/3 PM 가드레일(1·5): 마감은 모든 제출 대상이 승인된 뒤, 앞선 달이 모두 마감된 뒤에만 한다. 마감하면 같은 트랜잭션에서
 * 다음 달 회차와 그해 첨부1 원장의 제출 대상을 연다(12월 제외). 다음 달이 이미 있으면(철회로 다시 연 달을 재마감) 건드리지 않는다.
 */
@Service
public class CycleCloseService {

    static final int MAX_REASON_LENGTH = 500;
    static final String AUDIT_CLOSED = "CYCLE_CLOSED";
    static final String AUDIT_REOPENED = "CYCLE_REOPENED";
    static final String AUDIT_OPENED = "CYCLE_OPENED";

    private final CycleCloseRepository repository;
    private final CycleLockGuard cycleLockGuard;
    private final UserQueryService userQueryService;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public CycleCloseService(CycleCloseRepository repository, CycleLockGuard cycleLockGuard,
            UserQueryService userQueryService, JsonMapper jsonMapper, Clock clock) {
        this.repository = repository;
        this.cycleLockGuard = cycleLockGuard;
        this.userQueryService = userQueryService;
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    /** API-SY-05 */
    @Transactional
    public CycleResponse close(long actorId, long collectionCycleId, CycleCloseRequest request) {
        return close(actorId, collectionCycleId, requireRowVersion(request), requireReason(request));
    }

    /** 집계 제안 확정 시 회차 잠금 안에서 현재 제출 상태를 다시 확인한다. */
    @Transactional
    public CycleResponse closeForAggregate(long actorId, long collectionCycleId, String reason) {
        return close(actorId, collectionCycleId, null, reason);
    }

    private CycleResponse close(long actorId, long collectionCycleId, Integer requestedRowVersion, String reason) {
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = lock(collectionCycleId);
        if (CycleLockGuard.CLOSED.equals(cycle.collectionCycleStatus())) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 마감된 회차입니다.");
        }
        if (CycleLockGuard.NOT_OPENED.equals(cycle.collectionCycleStatus())) {
            throw new BusinessException(ErrorCode.CONFLICT, "아직 열리지 않은 회차입니다.");
        }
        verify(requestedRowVersion, cycle);
        cycleLockGuard.requireEarlierClosed(collectionCycleId);
        if (repository.hasAggregateBlockers(collectionCycleId)) {
            throw new BusinessException(ErrorCode.CONFLICT, "확정을 막는 제출 대상이 있습니다. 현재 제출 상태를 확인해 주세요.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        repository.close(collectionCycleId, actorId, now);
        repository.insertAudit(actorId, AUDIT_CLOSED, collectionCycleId, detail(reason), now);
        openNextMonth(actorId, collectionCycleId, now);
        return lock(collectionCycleId);
    }

    /**
     * 다음 달 회차가 미개시면 열고, 없으면 만든다(갭 기준은 최신 개정, 마감은 그다음 달 10일 18:00 KST, 등록 SQL과 같음).
     * 이미 열렸거나 마감됐으면(철회로 다시 연 달을 재마감) 건드리지 않는다.
     */
    private void openNextMonth(long actorId, long closedCycleId, OffsetDateTime now) {
        repository.insertNextCycle(closedCycleId, now).ifPresent(next -> opened(actorId, next, "이전 회차 마감", now));
    }

    /** 계획 기준선 승인 뒤 부른다. 그해 첨부1 원장의 기준선이 모두 승인됐으면 미개시 1월 회차를 연다(12/3 결정). */
    @Transactional(propagation = Propagation.MANDATORY)
    public void openFirstMonthIfBaselinesApproved(long actorId, int planningYear, OffsetDateTime now) {
        repository.lockFirstMonthIfNotOpened(planningYear)
                .flatMap(locked -> repository.openFirstMonth(planningYear, now))
                .ifPresent(january -> opened(actorId, january, "계획 기준선 승인", now));
    }

    private void opened(long actorId, long cycleId, String reason, OffsetDateTime now) {
        repository.insertTargetsForYearLedgers(cycleId);
        repository.insertAudit(actorId, AUDIT_OPENED, cycleId, detail(reason), now);
    }

    /** API-SY-06 */
    @Transactional
    public CycleResponse reopen(long actorId, long collectionCycleId, CycleCloseRequest request) {
        int requestedRowVersion = requireRowVersion(request);
        String reason = requireReason(request);
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = lock(collectionCycleId);
        if (!CycleLockGuard.CLOSED.equals(cycle.collectionCycleStatus())) {
            throw new BusinessException(ErrorCode.CONFLICT, "마감된 회차만 다시 열 수 있습니다.");
        }
        verify(requestedRowVersion, cycle);
        // 12/3 가드레일: 지난 달은 승인 철회로만 다시 연다. 수동 재개는 가장 최근 마감 회차만(뒤 달이 마감돼 있으면 거부).
        // shortcut: 재개 조건은 PM 결정 전 기본값이다(API-SY-06).
        if (repository.hasLaterClosed(collectionCycleId)) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "가장 최근에 마감한 회차만 다시 열 수 있습니다. 지난 달을 고치려면 그 달 승인을 철회해 주세요.");
        }
        reopenLocked(actorId, collectionCycleId, reason, OffsetDateTime.now(clock));
        return lock(collectionCycleId);
    }

    /** 철회는 회차를 먼저 배타 잠금한 뒤 원장을 잠근다. */
    @Transactional(propagation = Propagation.MANDATORY)
    public Optional<CycleResponse> lockForRevocation(long documentVersionId) {
        return repository.findForUpdateByVersion(documentVersionId);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void reopenForRevocation(CycleResponse cycle, long actorId, String reason, OffsetDateTime now) {
        if (CycleLockGuard.CLOSED.equals(cycle.collectionCycleStatus())) {
            reopenLocked(actorId, cycle.collectionCycleId(), reason == null || reason.isBlank() ? "승인 철회" : reason,
                    now);
        }
    }

    private void reopenLocked(long actorId, long cycleId, String reason, OffsetDateTime now) {
        repository.reopen(cycleId, now);
        repository.insertAudit(actorId, AUDIT_REOPENED, cycleId, detail(reason), now);
    }

    private CycleResponse lock(long collectionCycleId) {
        return repository.findForUpdate(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND, "수집 회차가 없습니다."));
    }

    private static void verify(Integer requestedRowVersion, CycleResponse cycle) {
        if (requestedRowVersion != null) {
            RowVersions.verify(requestedRowVersion, cycle.collectionCycleRowVersion());
        }
    }

    private static int requireRowVersion(CycleCloseRequest request) {
        if (request == null || request.collectionCycleRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "collection_cycle_row_version은 필수입니다.");
        }
        return request.collectionCycleRowVersion();
    }

    /** 사유는 1~500자. 이모지도 한 글자로 센다. */
    private static String requireReason(CycleCloseRequest request) {
        String reason = request == null ? null : request.reason();
        if (reason == null || reason.isBlank() || reason.codePointCount(0, reason.length()) > MAX_REASON_LENGTH) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "사유는 1~" + MAX_REASON_LENGTH + "자로 적어 주세요.");
        }
        return reason.strip();
    }

    private String detail(String reason) {
        return jsonMapper.writeValueAsString(Map.of("reason", reason == null ? "" : reason));
    }
}
