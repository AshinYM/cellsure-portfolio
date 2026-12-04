package com.g1_3.cellsure.domain.gap.service;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Set;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.JsonNode;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.PolicyRevisionRequest;
import com.g1_3.cellsure.domain.gap.dto.PolicyView;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapPolicyRepository;
import com.g1_3.cellsure.domain.gap.repository.GapPolicyRepository.NewGapPolicy;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 갭 기준 조회·개정(API-GP-02·03, FR-M2-10·11). 경영기획만 한다.
 * - 개정은 불변 행 추가다. 이미 시작한 회차의 기준과 계산된 갭은 바꾸지 않는다
 * - 새 개정을 어느 회차에 걸지는 D-14 미결이라 회차 연결은 하지 않는다. 회차보다 새 개정은 "차기 기준"으로 보여 준다
 * - 예외 규칙·Ping 규칙은 요청에 없어 최신 개정의 값을 그대로 잇는다(하위 구조 D-18 미결)
 */
@Service
public class GapPolicyService {

    static final Set<String> OPERATORS = Set.of("AND", "OR");
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    public static final String AUDIT_REVISED = "GAP_POLICY_REVISED";
    static final String AUDIT_TARGET_TYPE = "GAP_POLICY";

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final GapPolicyRepository gapPolicyRepository;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public GapPolicyService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            GapContextQueryRepository gapContextQueryRepository, GapPolicyRepository gapPolicyRepository,
            AuditEventRepository auditEventRepository, Clock clock, CycleLockGuard cycleLockGuard) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.gapPolicyRepository = gapPolicyRepository;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    /** API-GP-02 */
    @Transactional(readOnly = true)
    public PolicyView policies(long actorId, long collectionCycleId) {
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = requireCycle(collectionCycleId);
        GapPolicyResponse current = gapContextQueryRepository.findPolicyForCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        GapPolicyResponse planned = gapPolicyRepository.findLatestPolicyAfter(current.gapPolicyRevisionNo())
                .orElse(null);
        return new PolicyView(cycle, current, planned);
    }

    /** API-GP-03 */
    @Transactional
    public GapPolicyResponse revise(long actorId, long collectionCycleId, PolicyRevisionRequest request) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpen(collectionCycleId);
        requirePositive(request.gapPolicyRateThreshold());
        requirePositive(request.gapPolicyAmountThreshold());
        if (request.gapPolicyRateThreshold() == null && request.gapPolicyAmountThreshold() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "증감률·금액 기준 중 하나는 있어야 합니다.");
        }
        String operator = request.gapPolicyThresholdOperator();
        if (operator != null && !OPERATORS.contains(operator)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "gap_policy_threshold_operator는 AND 또는 OR입니다.");
        }
        requireCycle(collectionCycleId);
        GapPolicyResponse base = latest();
        GapPolicyResponse saved = saveRevision(actorId, request.gapPolicyRateThreshold(),
                request.gapPolicyAmountThreshold(), operator == null ? base.gapPolicyThresholdOperator() : operator,
                base.gapPolicyExceptionRules(), base.gapPolicyPingRules(), base);
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_REVISED, AUDIT_TARGET_TYPE,
                String.valueOf(saved.gapPolicyId()), saved.gapPolicyCreatedAt()));
        return saved;
    }

    /**
     * Ping 설정 저장(API-NT-03)도 Ping 규칙만 바꾼 새 개정으로 남긴다. 기준값은 최신 개정을 잇는다.
     * 감사 기록은 PingSettingsService가 PING_SETTINGS_UPDATED로 남긴다(갭 기준 변경으로 보이지 않게, QA #9 후속).
     */
    @Transactional
    public GapPolicyResponse revisePingRules(long actorId, JsonNode pingRules) {
        GapPolicyResponse base = latest();
        return saveRevision(actorId, base.gapPolicyRateThreshold(), base.gapPolicyAmountThreshold(),
                base.gapPolicyThresholdOperator(), base.gapPolicyExceptionRules(), pingRules, base);
    }

    private GapPolicyResponse saveRevision(long actorId, BigDecimal rate, BigDecimal amount, String operator,
            JsonNode exceptionRules, JsonNode pingRules, GapPolicyResponse base) {
        OffsetDateTime now = OffsetDateTime.now(clock);
        long id;
        try {
            id = gapPolicyRepository.insert(new NewGapPolicy(base.gapPolicyRevisionNo() + 1, rate, amount, operator,
                    exceptionRules.toString(), pingRules.toString(), actorId, now));
        } catch (DuplicateKeyException e) {
            throw new BusinessException(ErrorCode.CONFLICT, "다른 사용자가 먼저 기준을 바꿨습니다. 다시 불러와 주세요.");
        }
        return gapPolicyRepository.findPolicy(id).orElseThrow(() -> new BusinessException(ErrorCode.INTERNAL_ERROR));
    }

    private GapPolicyResponse latest() {
        return gapPolicyRepository.findLatestPolicy()
                .orElseThrow(() -> new BusinessException(ErrorCode.DECISION_REQUIRED, "처음 갭 기준이 아직 없습니다."));
    }

    private CycleResponse requireCycle(long collectionCycleId) {
        return cycleQueryRepository.findCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }

    /** 판정이 초과(>)라 0이면 조금만 바뀌어도 모두 갭이 된다(QA #7). null은 그 기준을 쓰지 않음. 허용 범위는 D-05 미결이라 추천안. */
    private static void requirePositive(BigDecimal value) {
        if (value != null && value.signum() <= 0) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "갭 기준은 0보다 큰 값으로 적어 주세요.");
        }
    }
}
