package com.g1_3.cellsure.domain.aggregate.service;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentItemResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentRequest;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentSetResponse;
import com.g1_3.cellsure.domain.aggregate.repository.AdjustmentRepository;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 월별 Contingency 개정 저장·이력(CELL-94, API-AG-02·03, FR-M4-02·03).
 * 경영기획만 입력하고 승인 없이 저장 즉시 전사 집계에 반영한다(Q-T4·Q-C10 11/9). 회사 제출 수치는 건드리지 않는다.
 * 저장할 때마다 회차 안에서 새 개정을 만들어 금액·사유·입력자 이력을 남긴다.
 */
@Service
@Transactional(readOnly = true)
public class AdjustmentService {

    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_ADJUSTMENT_SAVED = "ADJUSTMENT_SAVED";
    static final String AUDIT_TARGET_TYPE = "ADJUSTMENT_SET";
    /** API 명세 AdjustmentItem 금액 형식. 지수 표기(1E3)는 받지 않는다. */
    private static final Pattern DECIMAL = Pattern.compile("^-?[0-9]+(\\.[0-9]+)?$");

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final AdjustmentRepository adjustmentRepository;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public AdjustmentService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            AdjustmentRepository adjustmentRepository, AuditEventRepository auditEventRepository, Clock clock, CycleLockGuard cycleLockGuard) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.adjustmentRepository = adjustmentRepository;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    /** API-AG-03. 항목이 비어 있으면 모든 달을 0으로 되돌리는 개정이다. 0·음수 금액도 받는다. */
    @Transactional
    public AdjustmentResponse save(long actorId, long collectionCycleId, AdjustmentRequest request) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpen(collectionCycleId);
        List<ValidItem> items = validate(request);
        requireCycle(collectionCycleId);
        OffsetDateTime now = OffsetDateTime.now(clock);
        AdjustmentSetResponse set;
        try {
            set = adjustmentRepository.insertSet(collectionCycleId, actorId, now);
        } catch (DuplicateKeyException e) {
            throw new BusinessException(ErrorCode.CONFLICT, "다른 사람이 같은 회차의 Contingency를 먼저 저장했습니다. 새로 불러온 뒤 다시 저장하세요.");
        }
        List<AdjustmentItemResponse> saved = items.stream()
                .map(item -> adjustmentRepository.insertItem(set.adjustmentSetId(), item.month(), item.amount(),
                        item.reason()))
                .toList();
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_ADJUSTMENT_SAVED, AUDIT_TARGET_TYPE,
                String.valueOf(set.adjustmentSetId()), now));
        return new AdjustmentResponse(set, saved);
    }

    /** API-AG-02. 회차의 개정 이력 전체. 오래된 개정부터 */
    public List<AdjustmentResponse> history(long actorId, long collectionCycleId) {
        userQueryService.requirePlanner(actorId);
        requireCycle(collectionCycleId);
        return withItems(adjustmentRepository.findSets(collectionCycleId));
    }

    /** 회차의 최신 개정. 전사 집계와 시나리오 저장이 쓴다(권한 검사는 호출한 쪽에서 한다). */
    public Optional<AdjustmentResponse> latest(long collectionCycleId) {
        return adjustmentRepository.findLatestSet(collectionCycleId).map(set -> withItems(List.of(set)).getFirst());
    }

    /** 시나리오에 저장해 둔 개정. 개정은 지우지 않으므로 없으면 데이터 오류다. */
    public AdjustmentResponse find(long adjustmentSetId) {
        AdjustmentSetResponse set = adjustmentRepository.findSet(adjustmentSetId)
                .orElseThrow(() -> new IllegalStateException("시나리오가 가리키는 Contingency 개정이 없습니다: " + adjustmentSetId));
        return withItems(List.of(set)).getFirst();
    }

    private List<AdjustmentResponse> withItems(List<AdjustmentSetResponse> sets) {
        List<AdjustmentItemResponse> items = adjustmentRepository.findItems(
                sets.stream().map(AdjustmentSetResponse::adjustmentSetId).toList());
        return sets.stream()
                .map(set -> new AdjustmentResponse(set, items.stream()
                        .filter(item -> item.adjustmentSetId().equals(set.adjustmentSetId())).toList()))
                .toList();
    }

    private void requireCycle(long collectionCycleId) {
        cycleQueryRepository.findCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }

    record ValidItem(YearMonth month, BigDecimal amount, String reason) {
    }

    static List<ValidItem> validate(AdjustmentRequest request) {
        if (request == null || request.items() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "items는 필수입니다.");
        }
        List<ValidItem> items = request.items().stream().map(AdjustmentService::validate).toList();
        Set<YearMonth> months = new HashSet<>(items.stream().map(ValidItem::month).toList());
        if (months.size() != items.size()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "같은 달을 두 번 입력했습니다.");
        }
        return items;
    }

    private static ValidItem validate(AdjustmentRequest.Item item) {
        if (item == null || item.adjustmentItemPeriodMonth() == null || item.adjustmentItemAmount() == null
                || item.adjustmentItemReason() == null || item.adjustmentItemReason().isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "항목마다 적용 월, 금액, 사유가 필요합니다.");
        }
        if (!DECIMAL.matcher(item.adjustmentItemAmount()).matches()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "금액은 숫자 문자열입니다(예: -1500.5).");
        }
        try {
            return new ValidItem(YearMonth.parse(item.adjustmentItemPeriodMonth()),
                    new BigDecimal(item.adjustmentItemAmount()), item.adjustmentItemReason().strip());
        } catch (DateTimeParseException e) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "적용 월은 YYYY-MM 형식입니다.");
        }
    }
}
