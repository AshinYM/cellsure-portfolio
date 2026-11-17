package com.g1_3.cellsure.domain.aggregate.service;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioDifferenceResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioRequest;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioVersionResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioViewResponse;
import com.g1_3.cellsure.domain.aggregate.repository.ScenarioRepository;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 시나리오(시점 스냅샷) 저장·재현·비교(CELL-94, API-AG-04~07, FR-M4-04). 경영기획만 쓴다.
 * 저장 시점 원장별 현재 반영 승인과 회차 최신 Contingency 개정을 서버가 기록하고, 조회할 때 그 구성으로 다시 계산한다.
 * 이후 승인·철회·새 Contingency가 생겨도 저장된 시나리오는 바뀌지 않는다(11/9).
 */
@Service
@Transactional(readOnly = true)
public class ScenarioService {

    static final String FULL_REVIEW = "FULL_REVIEW";
    /** 유효성 코드는 확정 enum 아님 TBD(D-04). 철회 뒤 무효 표시(D-03) 전까지는 저장 시 VALID만 쓴다. */
    static final String VALID = "VALID";
    static final String AUDIT_SCENARIO_SAVED = "SCENARIO_SAVED";
    static final String AUDIT_TARGET_TYPE = "SCENARIO";

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final ScenarioRepository scenarioRepository;
    private final LedgerRepository ledgerRepository;
    private final AdjustmentService adjustmentService;
    private final AggregateService aggregateService;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;

    public ScenarioService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            ScenarioRepository scenarioRepository, LedgerRepository ledgerRepository,
            AdjustmentService adjustmentService, AggregateService aggregateService,
            AuditEventRepository auditEventRepository, Clock clock) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.scenarioRepository = scenarioRepository;
        this.ledgerRepository = ledgerRepository;
        this.adjustmentService = adjustmentService;
        this.aggregateService = aggregateService;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
    }

    /** API-AG-05. 이름 중복 정책은 근거가 없어(D-09) 막지 않는다. */
    @Transactional
    public ScenarioViewResponse save(long actorId, ScenarioRequest request) {
        userQueryService.requirePlanner(actorId);
        if (request == null || request.scenarioName() == null || request.scenarioName().isBlank()
                || request.collectionCycleId() == null || request.templateId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "scenario_name, collection_cycle_id, template_id는 필수입니다.");
        }
        CycleResponse cycle = cycleQueryRepository.findCycle(request.collectionCycleId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        String scope = scenarioRepository.findTemplateWorkflowScope(request.templateId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!FULL_REVIEW.equals(scope)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "시나리오는 첨부1 양식만 저장합니다.");
        }
        Long adjustmentSetId = adjustmentService.latest(cycle.collectionCycleId())
                .map(adjustment -> adjustment.set().adjustmentSetId()).orElse(null);
        OffsetDateTime now = OffsetDateTime.now(clock);
        ScenarioResponse scenario = scenarioRepository.insert(cycle.collectionCycleId(), request.templateId(),
                adjustmentSetId, request.scenarioName().strip(), VALID, actorId, now);
        scenarioRepository.insertCurrentVersions(scenario.scenarioId(), request.templateId(),
                cycle.collectionCyclePlanningYear());
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_SCENARIO_SAVED, AUDIT_TARGET_TYPE,
                String.valueOf(scenario.scenarioId()), now));
        return view(scenario);
    }

    /** API-AG-04. 회차의 저장 시나리오. 오래된 것부터 */
    public List<ScenarioResponse> list(long actorId, long collectionCycleId) {
        userQueryService.requirePlanner(actorId);
        cycleQueryRepository.findCycle(collectionCycleId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return scenarioRepository.findByCycle(collectionCycleId);
    }

    /** API-AG-06. 저장한 승인 구성·Contingency 개정으로 다시 계산한다. 현재 값으로 바꾸지 않는다. */
    public ScenarioViewResponse get(long actorId, long scenarioId) {
        userQueryService.requirePlanner(actorId);
        return view(find(scenarioId));
    }

    /** API-AG-07. 시점이 다른 두 시나리오를 승인분·조정분으로 나눠 오른쪽 - 왼쪽으로 비교한다(11/9). */
    public ScenarioDifferenceResponse compare(long actorId, long leftScenarioId, long rightScenarioId) {
        userQueryService.requirePlanner(actorId);
        ScenarioViewResponse left = view(find(leftScenarioId));
        ScenarioViewResponse right = view(find(rightScenarioId));
        return new ScenarioDifferenceResponse(left, right,
                differences(left.aggregate().values(), right.aggregate().values()));
    }

    private ScenarioResponse find(long scenarioId) {
        return scenarioRepository.find(scenarioId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }

    private ScenarioViewResponse view(ScenarioResponse scenario) {
        List<ScenarioVersionResponse> versions = scenarioRepository.findVersions(scenario.scenarioId());
        AdjustmentResponse adjustment = scenario.adjustmentSetId() == null
                ? null
                : adjustmentService.find(scenario.adjustmentSetId());
        Map<Long, Long> approvals = versions.stream()
                .collect(Collectors.toMap(ScenarioVersionResponse::ledgerId, ScenarioVersionResponse::reviewEventId));
        return new ScenarioViewResponse(scenario, versions, adjustment, aggregateService.compose(
                ledgerRepository.findAllById(approvals.keySet()), approvals, adjustment, null, null));
    }

    private record Key(String periodMonth, String accountKey, String valueType) {

        static Key of(AggregateValueResponse value) {
            return new Key(value.periodMonth(), value.accountKey(), value.valueType());
        }
    }

    private static final Comparator<Key> KEY_ORDER = Comparator.comparing(Key::periodMonth)
            .thenComparing(Key::accountKey, Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(Key::valueType, Comparator.nullsLast(Comparator.naturalOrder()));

    /** 한쪽에만 있는 줄은 없는 쪽을 0으로 본다. 양쪽 다 없는 금액(승인분 줄의 조정분 등)은 null로 둔다. */
    static List<AggregateValueResponse> differences(List<AggregateValueResponse> left,
            List<AggregateValueResponse> right) {
        Map<Key, AggregateValueResponse> lefts = left.stream().collect(Collectors.toMap(Key::of, Function.identity()));
        Map<Key, AggregateValueResponse> rights = right.stream().collect(Collectors.toMap(Key::of, Function.identity()));
        return Stream.concat(lefts.keySet().stream(), rights.keySet().stream()).distinct().sorted(KEY_ORDER).map(key -> {
            AggregateValueResponse l = lefts.get(key);
            AggregateValueResponse r = rights.get(key);
            return new AggregateValueResponse(key.periodMonth(), key.accountKey(), key.valueType(),
                    minus(r, l, AggregateValueResponse::approvedAmount),
                    minus(r, l, AggregateValueResponse::adjustmentAmount),
                    minus(r, l, AggregateValueResponse::totalAmount));
        }).toList();
    }

    private static BigDecimal minus(AggregateValueResponse right, AggregateValueResponse left,
            Function<AggregateValueResponse, BigDecimal> amount) {
        BigDecimal r = right == null ? null : amount.apply(right);
        BigDecimal l = left == null ? null : amount.apply(left);
        if (r == null && l == null) {
            return null;
        }
        return (r == null ? BigDecimal.ZERO : r).subtract(l == null ? BigDecimal.ZERO : l);
    }
}
