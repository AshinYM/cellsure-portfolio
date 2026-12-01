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
    static final String REVENUE_ACCOUNT = "매출액";
    static final String EXPENSE_ACCOUNT = "영업비용";
    static final String OPERATING_INCOME_ACCOUNT = "영업이익";
    /**
     * shortcut: 집계 계정(D-19)이 미결이라 첨부1 시트를 연결PL 계정에 고정 대응한다(매출 → 매출액, OpEx → 영업비용).
     * 계정 대응표가 정해지면 양식 설정으로 옮긴다.
     */
    static final Map<String, String> SEPARATE_LINES = Map.of(
            "매출_세부_IFRS15後", REVENUE_ACCOUNT,
            "OpEx_세부_IFRS15後", EXPENSE_ACCOUNT);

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
        boolean includeOperatingIncome = accountKey == null || OPERATING_INCOME_ACCOUNT.equals(accountKey);
        List<String> lines = SEPARATE_LINES.values().stream()
                .filter(line -> includeOperatingIncome || line.equals(accountKey)).sorted().toList();

        List<LineSum> separate = aggregateQueryRepository
                .sumApprovedBySheet(List.copyOf(current.approvals().values()), periodMonth).stream()
                .filter(sum -> lines.contains(SEPARATE_LINES.get(sum.line())))
                .map(sum -> new LineSum(sum.periodMonth(), SEPARATE_LINES.get(sum.line()), sum.valueType(),
                        sum.amount()))
                .toList();
        List<LineSum> subsidiary = aggregateQueryRepository.sumLatestAttachment2(Attachment2Layout.TEMPLATE_KEY, year,
                SUBSIDIARY_ENTITY, lines, periodMonth);
        List<ConsolidatedValueResponse> values = merge(separate, subsidiary).stream()
                .filter(value -> accountKey == null || accountKey.equals(value.accountKey()))
                .toList();
        return new ConsolidatedResponse(aggregateService.usedVersions(current.ledgers(), current.approvals()),
                values, false);
    }

    private record Key(String periodMonth, String accountKey, String valueType) {

        static Key of(LineSum sum) {
            return new Key(sum.periodMonth().toString(), sum.line(), sum.valueType());
        }

        static Key of(ConsolidatedValueResponse value) {
            return new Key(value.periodMonth(), value.accountKey(), value.valueType());
        }
    }

    private record PeriodType(String periodMonth, String valueType) {

        static PeriodType of(ConsolidatedValueResponse value) {
            return new PeriodType(value.periodMonth(), value.valueType());
        }
    }

    private static final Comparator<Key> KEY_ORDER = Comparator.comparing(Key::periodMonth)
            .thenComparing(Key::accountKey).thenComparing(Key::valueType);

    /**
     * 같은 월·계정·값 유형끼리 맞춘다. 별도의 여러 시트가 한 계정에 모이면 더한다.
     * 같은 월·값 유형에 매출액과 영업비용이 모두 있으면 영업이익(매출액 − 영업비용)을 각 항목별로 계산해 붙인다.
     */
    static List<ConsolidatedValueResponse> merge(List<LineSum> separate, List<LineSum> subsidiary) {
        Map<Key, BigDecimal> separates = sumByKey(separate);
        Map<Key, BigDecimal> subsidiaries = sumByKey(subsidiary);
        List<ConsolidatedValueResponse> base = Stream.concat(separates.keySet().stream(), subsidiaries.keySet().stream())
                .distinct()
                .map(key -> {
                    BigDecimal s = separates.get(key);
                    BigDecimal sub = subsidiaries.get(key);
                    BigDecimal total = (s == null ? BigDecimal.ZERO : s).add(sub == null ? BigDecimal.ZERO : sub);
                    return new ConsolidatedValueResponse(key.periodMonth(), key.accountKey(), key.valueType(), s, sub,
                            total);
                })
                .toList();
        return Stream.concat(base.stream(), operatingIncomes(base).stream())
                .sorted(Comparator.comparing(Key::of, KEY_ORDER))
                .toList();
    }

    private static List<ConsolidatedValueResponse> operatingIncomes(List<ConsolidatedValueResponse> base) {
        Map<PeriodType, ConsolidatedValueResponse> revenues = byPeriodType(base, REVENUE_ACCOUNT);
        Map<PeriodType, ConsolidatedValueResponse> expenses = byPeriodType(base, EXPENSE_ACCOUNT);
        return revenues.entrySet().stream()
                .filter(entry -> expenses.containsKey(entry.getKey()))
                .map(entry -> {
                    ConsolidatedValueResponse revenue = entry.getValue();
                    ConsolidatedValueResponse expense = expenses.get(entry.getKey());
                    return new ConsolidatedValueResponse(
                            entry.getKey().periodMonth(),
                            OPERATING_INCOME_ACCOUNT,
                            entry.getKey().valueType(),
                            subtract(revenue.separateAmount(), expense.separateAmount()),
                            subtract(revenue.subsidiaryAmount(), expense.subsidiaryAmount()),
                            subtract(revenue.consolidatedAmount(), expense.consolidatedAmount()));
                })
                .toList();
    }

    private static Map<PeriodType, ConsolidatedValueResponse> byPeriodType(List<ConsolidatedValueResponse> values,
            String accountKey) {
        return values.stream()
                .filter(value -> accountKey.equals(value.accountKey()))
                .collect(Collectors.toMap(PeriodType::of, value -> value));
    }

    private static BigDecimal subtract(BigDecimal revenue, BigDecimal expense) {
        return revenue != null && expense != null ? revenue.subtract(expense) : null;
    }

    private static Map<Key, BigDecimal> sumByKey(List<LineSum> sums) {
        return sums.stream().collect(Collectors.toMap(Key::of, LineSum::amount, BigDecimal::add));
    }
}
