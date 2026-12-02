package com.g1_3.cellsure.domain.aggregate.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.aggregate.dto.ConsolidatedValueResponse;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository.LineSum;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService.CurrentApprovals;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.parse.layout.Attachment2Layout;
import com.g1_3.cellsure.domain.user.service.UserQueryService;

/** API-AG-09 연결 합산 영업이익 계산(매출액 − 영업비용) 단위 시험. */
class ConsolidatedServiceTest {

    static final YearMonth MAY = YearMonth.of(2099, 5);
    static final YearMonth JUNE = YearMonth.of(2099, 6);

    @Test
    void 매출액과_영업비용이_모두_있으면_월과_값_유형별로_영업이익을_계산해_추가한다() {
        List<LineSum> separate = List.of(
                line(MAY, "매출액", "PLAN", "100.5"),
                line(MAY, "영업비용", "PLAN", "40.25"),
                line(MAY, "매출액", "ESTIMATE", "30"),
                line(MAY, "영업비용", "ESTIMATE", "50"));
        List<LineSum> subsidiary = List.of(
                line(MAY, "매출액", "PLAN", "200"),
                line(MAY, "영업비용", "PLAN", "150"));

        List<ConsolidatedValueResponse> values = ConsolidatedService.merge(separate, subsidiary);

        assertThat(values).extracting(ConsolidatedValueResponse::periodMonth, ConsolidatedValueResponse::accountKey,
                ConsolidatedValueResponse::valueType, v -> plain(v.separateAmount()),
                v -> plain(v.subsidiaryAmount()), v -> plain(v.consolidatedAmount()))
                .containsExactly(
                        tuple("2099-05", "매출액", "ESTIMATE", "30", null, "30"),
                        tuple("2099-05", "매출액", "PLAN", "100.5", "200", "300.5"),
                        tuple("2099-05", "영업비용", "ESTIMATE", "50", null, "50"),
                        tuple("2099-05", "영업비용", "PLAN", "40.25", "150", "190.25"),
                        tuple("2099-05", "영업이익", "ESTIMATE", "-20", null, "-20"),
                        tuple("2099-05", "영업이익", "PLAN", "60.25", "50", "110.25"));
    }

    @Test
    void 별도나_자회사_중_한쪽만_있으면_그쪽_영업이익은_null이고_둘_다_있는_항목만_계산한다() {
        List<LineSum> separate = List.of(
                line(MAY, "매출액", "PLAN", "100"),
                line(JUNE, "매출액", "PLAN", "100"));
        List<LineSum> subsidiary = List.of(
                line(MAY, "영업비용", "PLAN", "40"),
                line(JUNE, "매출액", "PLAN", "200"),
                line(JUNE, "영업비용", "PLAN", "80"));

        List<ConsolidatedValueResponse> values = ConsolidatedService.merge(separate, subsidiary);

        assertThat(values).filteredOn(v -> "영업이익".equals(v.accountKey()))
                .extracting(ConsolidatedValueResponse::periodMonth, ConsolidatedValueResponse::valueType,
                        v -> plain(v.separateAmount()), v -> plain(v.subsidiaryAmount()),
                        v -> plain(v.consolidatedAmount()))
                .containsExactly(
                        tuple("2099-05", "PLAN", null, null, "60"),
                        tuple("2099-06", "PLAN", null, "120", "220"));
    }

    @Test
    void 매출액이나_영업비용_중_하나만_있으면_영업이익을_추가하지_않는다() {
        List<LineSum> separate = List.of(line(MAY, "매출액", "PLAN", "100"));
        List<LineSum> subsidiary = List.of(line(JUNE, "영업비용", "PLAN", "50"));

        List<ConsolidatedValueResponse> values = ConsolidatedService.merge(separate, subsidiary);

        assertThat(values).extracting(ConsolidatedValueResponse::accountKey)
                .containsExactly("매출액", "영업비용");
    }

    @Test
    void account_key로_영업이익을_요청하면_매출액과_영업비용을_읽어_영업이익만_돌려준다() {
        UserQueryService userQueryService = mock(UserQueryService.class);
        CycleQueryRepository cycleQueryRepository = mock(CycleQueryRepository.class);
        AggregateQueryRepository aggregateQueryRepository = mock(AggregateQueryRepository.class);
        AggregateService aggregateService = mock(AggregateService.class);
        ConsolidatedService service = new ConsolidatedService(userQueryService, cycleQueryRepository,
                aggregateQueryRepository, aggregateService);

        given(cycleQueryRepository.findCycle(1L)).willReturn(Optional.of(
                new CycleResponse(1L, 2099, LocalDate.of(2099, 9, 1), 1L, null, "OPEN", null, null, null, 1)));
        given(aggregateService.currentApprovals(2099)).willReturn(new CurrentApprovals(List.of(), Map.of(10L, 20L)));
        given(aggregateService.usedVersions(any(), any())).willReturn(List.of());
        given(aggregateQueryRepository.sumApprovedBySheet(List.of(20L), null)).willReturn(List.of(
                line(MAY, "매출_세부_IFRS15後", "PLAN", "100"),
                line(MAY, "OpEx_세부_IFRS15後", "PLAN", "40")));
        given(aggregateQueryRepository.sumLatestAttachment2(eq(Attachment2Layout.TEMPLATE_KEY), eq(2099),
                eq(ConsolidatedService.SUBSIDIARY_ENTITY), eq(List.of("매출액", "영업비용")), eq(null)))
                .willReturn(List.of(
                        line(MAY, "매출액", "PLAN", "300"),
                        line(MAY, "영업비용", "PLAN", "120")));

        List<ConsolidatedValueResponse> onlyOperatingIncome = service.consolidated(1L, 1L, "영업이익", null).values();

        assertThat(onlyOperatingIncome).extracting(ConsolidatedValueResponse::periodMonth,
                ConsolidatedValueResponse::accountKey, ConsolidatedValueResponse::valueType,
                v -> plain(v.separateAmount()), v -> plain(v.subsidiaryAmount()), v -> plain(v.consolidatedAmount()))
                .containsExactly(tuple("2099-05", "영업이익", "PLAN", "60", "180", "240"));
    }

    private static LineSum line(YearMonth month, String line, String valueType, String amount) {
        return new LineSum(month, line, valueType, new BigDecimal(amount));
    }

    private static String plain(BigDecimal value) {
        return value == null ? null : value.stripTrailingZeros().toPlainString();
    }
}
