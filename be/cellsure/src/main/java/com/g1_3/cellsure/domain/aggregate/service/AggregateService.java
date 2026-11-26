package com.g1_3.cellsure.domain.aggregate.service;

import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.OrganizationValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.UsedVersionResponse;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 현재 승인 구성의 전사 집계(CELL-93, API-AG-01, FR-M4-01, FR-M3-23). 경영기획만 본다.
 * 회차의 계획 연도에 속한 첨부1 원장 전체가 대상이다(이번 회차 제출 대상이 아니어도, 11/16 사용자 결정).
 * 원장마다 현재 반영 승인 하나만 더하므로, 승인 전 새 제출이나 반려본은 들어가지 않고 직전 승인값이 남는다.
 * 승인본이 한 번도 없는 원장은 used_versions에만 나오고 합계에는 없다(최초 승인본 부재 D-11 미결).
 * 회차의 최신 Contingency 개정을 별도 줄로 더한다(CELL-94, FR-M4-02).
 */
@Service
@Transactional(readOnly = true)
public class AggregateService {

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final AggregateQueryRepository aggregateQueryRepository;
    private final LedgerRepository ledgerRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final AdjustmentService adjustmentService;

    public AggregateService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            AggregateQueryRepository aggregateQueryRepository, LedgerRepository ledgerRepository,
            ReviewEventRepository reviewEventRepository, DocumentVersionRepository documentVersionRepository,
            AdjustmentService adjustmentService) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.aggregateQueryRepository = aggregateQueryRepository;
        this.ledgerRepository = ledgerRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.adjustmentService = adjustmentService;
    }

    public AggregateResponse aggregate(long actorId, long collectionCycleId, String accountKey, YearMonth periodMonth) {
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = cycleQueryRepository.findCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        CurrentApprovals current = currentApprovals(cycle.collectionCyclePlanningYear());
        return compose(current.ledgers(), current.approvals(),
                adjustmentService.latest(collectionCycleId).orElse(null), accountKey, periodMonth);
    }

    /** 그 해 첨부1 원장 전체와, 승인본이 있는 원장의 현재 반영 승인 사건(원장 id → 승인 사건 id). */
    public record CurrentApprovals(List<Ledger> ledgers, Map<Long, Long> approvals) {

        public CurrentApprovals {
            ledgers = List.copyOf(ledgers);
            approvals = Map.copyOf(approvals);
        }
    }

    public CurrentApprovals currentApprovals(int planningYear) {
        List<Ledger> ledgers = ledgerRepository.findAllById(aggregateQueryRepository.findLedgerIds(planningYear));
        return new CurrentApprovals(ledgers, ledgers.stream()
                .filter(ledger -> ledger.getCurrentReviewEventId() != null)
                .collect(Collectors.toMap(Ledger::getId, Ledger::getCurrentReviewEventId)));
    }

    /**
     * 원장별 승인 사건과 Contingency 개정으로 집계를 만든다. 현재 집계와 시나리오 재현(FR-M4-04)이 함께 쓴다.
     * Contingency는 월별 전사 총액이라 계정 없는 별도 줄로 붙이고, 계정으로 거르면 뺀다(11/9).
     * 조직별 금액(UI-13)은 같은 승인분을 원장별로 나눈 것이라 Contingency가 없다.
     */
    public AggregateResponse compose(List<Ledger> ledgers, Map<Long, Long> approvals, AdjustmentResponse adjustment,
            String accountKey, YearMonth periodMonth) {
        Stream<AggregateValueResponse> approved = aggregateQueryRepository
                .sumApproved(List.copyOf(approvals.values()), accountKey, periodMonth).stream()
                .map(sum -> new AggregateValueResponse(sum.periodMonth().toString(), sum.accountKey(), sum.valueType(),
                        sum.amount(), null, sum.amount()));
        Stream<AggregateValueResponse> contingency = adjustment == null || accountKey != null
                ? Stream.empty()
                : adjustment.items().stream()
                        .filter(item -> periodMonth == null
                                || periodMonth.toString().equals(item.adjustmentItemPeriodMonth()))
                        .map(item -> new AggregateValueResponse(item.adjustmentItemPeriodMonth(), null, null, null,
                                item.adjustmentItemAmount(), item.adjustmentItemAmount()));
        List<OrganizationValueResponse> organizationValues = aggregateQueryRepository
                .sumApprovedByLedger(List.copyOf(approvals.values()), accountKey, periodMonth).stream()
                .map(sum -> new OrganizationValueResponse(sum.ledgerId(), sum.periodMonth().toString(),
                        sum.accountKey(), sum.valueType(), sum.amount()))
                .toList();
        return new AggregateResponse(usedVersions(ledgers, approvals), Stream.concat(approved, contingency).toList(),
                adjustment == null ? null : adjustment.set(), organizationValues);
    }

    /** 원장별 사용 승인본. 승인 사건이 없는 원장은 reviewEvent·version이 null이다(D-11). */
    public List<UsedVersionResponse> usedVersions(List<Ledger> ledgers, Map<Long, Long> approvals) {
        Map<Long, ReviewEvent> events = byId(reviewEventRepository.findAllById(approvals.values()),
                ReviewEvent::getId);
        Map<Long, DocumentVersion> versions = byId(documentVersionRepository.findAllById(events.values().stream()
                .map(ReviewEvent::getDocumentVersionId).toList()), DocumentVersion::getId);
        return ledgers.stream()
                .sorted((x, y) -> x.getId().compareTo(y.getId()))
                .map(ledger -> {
                    ReviewEvent event = events.get(approvals.get(ledger.getId()));
                    DocumentVersion version = event == null ? null : versions.get(event.getDocumentVersionId());
                    return new UsedVersionResponse(LedgerResponse.from(ledger),
                            event == null ? null : ReviewEventResponse.from(event),
                            version == null ? null : DocumentVersionResponse.from(version));
                })
                .toList();
    }

    private static <T> Map<Long, T> byId(List<T> items, Function<T, Long> id) {
        return items.stream().collect(Collectors.toMap(id, Function.identity()));
    }
}
