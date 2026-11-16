package com.g1_3.cellsure.domain.aggregate.service;

import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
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

    public AggregateService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            AggregateQueryRepository aggregateQueryRepository, LedgerRepository ledgerRepository,
            ReviewEventRepository reviewEventRepository, DocumentVersionRepository documentVersionRepository) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.aggregateQueryRepository = aggregateQueryRepository;
        this.ledgerRepository = ledgerRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.documentVersionRepository = documentVersionRepository;
    }

    public AggregateResponse aggregate(long actorId, long collectionCycleId, String accountKey, YearMonth periodMonth) {
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = cycleQueryRepository.findCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        int year = cycle.collectionCyclePlanningYear();
        List<AggregateValueResponse> values = aggregateQueryRepository.sumApproved(year, accountKey, periodMonth)
                .stream()
                .map(sum -> new AggregateValueResponse(sum.periodMonth().toString(), sum.accountKey(), sum.valueType(),
                        sum.amount(), null, sum.amount()))
                .toList();
        return new AggregateResponse(usedVersions(aggregateQueryRepository.findLedgerIds(year)), values, null);
    }

    private List<UsedVersionResponse> usedVersions(List<Long> ledgerIds) {
        List<Ledger> ledgers = ledgerRepository.findAllById(ledgerIds);
        Map<Long, ReviewEvent> events = byId(reviewEventRepository.findAllById(ledgers.stream()
                .map(Ledger::getCurrentReviewEventId).filter(Objects::nonNull).toList()), ReviewEvent::getId);
        Map<Long, DocumentVersion> versions = byId(documentVersionRepository.findAllById(events.values().stream()
                .map(ReviewEvent::getDocumentVersionId).toList()), DocumentVersion::getId);
        return ledgers.stream()
                .sorted((x, y) -> x.getId().compareTo(y.getId()))
                .map(ledger -> {
                    ReviewEvent event = events.get(ledger.getCurrentReviewEventId());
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
