package com.g1_3.cellsure.domain.reason;

import static com.g1_3.cellsure.domain.gap.entity.ComparisonKind.PLAN_VS_CURRENT;
import static com.g1_3.cellsure.domain.gap.entity.ComparisonKind.PREVIOUS_VS_CURRENT;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.cell;
import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.reason.dto.AccountAmountResponse;
import com.g1_3.cellsure.domain.reason.service.AccountAmountSummary;
import com.g1_3.cellsure.domain.reason.service.ReasonCell;

class AccountAmountSummaryTest {

    @Test
    void 계정별로_추정_변경_차액만_더하고_계획_대비는_두_번_세지_않는다() {
        // 기획서 예시: 계획 100 → 승인 140 → 신규 150. 같은 칸이 두 비교에 모두 걸린다.
        List<AccountAmountResponse> amounts = AccountAmountSummary.summarize(List.of(
                cell(1, 23, PLAN_VS_CURRENT, true, "50", "광고비"),
                cell(2, 23, PREVIOUS_VS_CURRENT, true, "10", "광고비"),
                cell(3, 23, PREVIOUS_VS_CURRENT, true, "-30000", "인건비"),
                cell(4, 23, PREVIOUS_VS_CURRENT, true, "25000", "광고비")));

        assertThat(amounts).containsExactly(
                new AccountAmountResponse("광고비", new BigDecimal("25010")),
                new AccountAmountResponse("인건비", new BigDecimal("-30000")));
    }

    @Test
    void 계획_대비_셀만_묶인_계정은_금액을_0이_아니라_null로_둔다() {
        assertThat(AccountAmountSummary.summarize(List.of(cell(1, 23, PLAN_VS_CURRENT, true, "50", "광고비"))))
                .containsExactly(new AccountAmountResponse("광고비", null));
    }

    @Test
    void 한_계정에_단위가_섞이면_합치지_않는다() {
        List<AccountAmountResponse> amounts = AccountAmountSummary.summarize(List.of(
                cell(1, 23, PREVIOUS_VS_CURRENT, true, "10", "광고비"),
                new ReasonCell(2L, 23L, PREVIOUS_VS_CURRENT, true, new BigDecimal("20"), "광고비", "KRW")));

        assertThat(amounts).containsExactly(new AccountAmountResponse("광고비", null));
    }

    @Test
    void 계정_키가_없는_셀은_null_계정으로_모은다() {
        assertThat(AccountAmountSummary.summarize(List.of(
                cell(1, 23, PREVIOUS_VS_CURRENT, true, "10", null),
                cell(2, 23, PREVIOUS_VS_CURRENT, true, "5", null))))
                .containsExactly(new AccountAmountResponse(null, new BigDecimal("15")));
    }

    @Test
    void 연결_셀이_없으면_빈_목록이다() {
        assertThat(AccountAmountSummary.summarize(List.of())).isEmpty();
    }
}
