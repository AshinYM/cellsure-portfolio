package com.g1_3.cellsure.domain.aggregate.service;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.ConsolidatedResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ConsolidatedValueResponse;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository.LineSum;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService.CurrentApprovals;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.parse.layout.Attachment2Layout;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 연결 합산 조회(CELL-129, API-AG-09, FR-M4-07). 경영기획만 본다. 조회할 때 계산하고 저장하지 않는다.
 * 별도 = 전사 집계와 같은 현재 반영 승인본의 조직 합산(Contingency 미포함), 자회사 = 그 해 첨부2 파일의 '연결' 블록 총액.
 * 연결 = 별도 + 자회사 단순 합산이며 내부거래는 소거하지 않는다(내부거래 소거 전).
 */
@Service
@Transactional(readOnly = true)
public class ConsolidatedService {

    /** 자회사(투자회사) 한 곳의 값은 그 회사 첨부2의 '연결' 블록(그 회사 + 그 회사 자회사)이다. 총액 기준 줄만 쓴다. */
    static final String SUBSIDIARY_ENTITY = "연결";
    /**
     * shortcut: 집계 계정(D-19)이 미결이라 첨부1 시트를 연결PL 계정에 고정 대응한다(매출 → 매출액, OpEx → 영업비용).
     * 계정 대응표가 정해지면 양식 설정으로 옮긴다.
     */
    static final Map<String, String> SEPARATE_LINES = Map.of(
            "매출_세부_IFRS15後", "매출액",
            "OpEx_세부_IFRS15後", "영업비용");

    private final UserQueryService userQueryService;
    private final CycleQueryRepository cycleQueryRepository;
    private final AggregateQueryRepository aggregateQueryRepository;
    private final AggregateService aggregateService;

    public ConsolidatedService(UserQueryService userQueryService, CycleQueryRepository cycleQueryRepository,
            AggregateQueryRepository aggregateQueryRepository, AggregateService aggregateService) {
        this.userQueryService = userQueryService;
        this.cycleQueryRepository = cycleQueryRepository;
        this.aggregateQueryRepository = aggregateQueryRepository;
        this.aggregateService = aggregateService;
    }

    public ConsolidatedResponse consolidated(long actorId, long collectionCycleId, String accountKey,
            YearMonth periodMonth) {
        userQueryService.requirePlanner(actorId);
        CycleResponse cycle = cycleQueryRepository.findCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        int year = cycle.collectionCyclePlanningYear();
        CurrentApprovals current = aggregateService.currentApprovals(year);
        List<String> lines = SEPARATE_LINES.values().stream()
                .filter(line -> accountKey == null || line.equals(accountKey)).sorted().toList();

        List<LineSum> separate = aggregateQueryRepository
                .sumApprovedBySheet(List.copyOf(current.approvals().values()), periodMonth).stream()
                .filter(sum -> lines.contains(SEPARATE_LINES.get(sum.line())))
                .map(sum -> new LineSum(sum.periodMonth(), SEPARATE_LINES.get(sum.line()), sum.valueType(),
                        sum.amount()))
                .toList();
        List<LineSum> subsidiary = aggregateQueryRepository.sumLatestAttachment2(Attachment2Layout.TEMPLATE_KEY, year,
                SUBSIDIARY_ENTITY, lines, periodMonth);
        return new ConsolidatedResponse(aggregateService.usedVersions(current.ledgers(), current.approvals()),
                merge(separate, subsidiary), false);
    }

    private record Key(String periodMonth, String accountKey, String valueType) {

        static Key of(LineSum sum) {
            return new Key(sum.periodMonth().toString(), sum.line(), sum.valueType());
        }
    }

    private static final Comparator<Key> KEY_ORDER = Comparator.comparing(Key::periodMonth)
            .thenComparing(Key::accountKey).thenComparing(Key::valueType);

    /** 같은 월·계정·값 유형끼리 맞춘다. 별도의 여러 시트가 한 계정에 모이면 더한다. */
    static List<ConsolidatedValueResponse> merge(List<LineSum> separate, List<LineSum> subsidiary) {
        Map<Key, BigDecimal> separates = sumByKey(separate);
        Map<Key, BigDecimal> subsidiaries = sumByKey(subsidiary);
        return Stream.concat(separates.keySet().stream(), subsidiaries.keySet().stream()).distinct().sorted(KEY_ORDER)
                .map(key -> {
                    BigDecimal s = separates.get(key);
                    BigDecimal sub = subsidiaries.get(key);
                    BigDecimal total = (s == null ? BigDecimal.ZERO : s).add(sub == null ? BigDecimal.ZERO : sub);
                    return new ConsolidatedValueResponse(key.periodMonth(), key.accountKey(), key.valueType(), s, sub,
                            total);
                })
                .toList();
    }

    private static Map<Key, BigDecimal> sumByKey(List<LineSum> sums) {
        return sums.stream().collect(Collectors.toMap(Key::of, LineSum::amount, BigDecimal::add));
    }
}
