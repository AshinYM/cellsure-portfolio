package com.g1_3.cellsure.domain.parse.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.g1_3.cellsure.domain.parse.service.ScaleOutlierCheck.Hit;
import com.g1_3.cellsure.domain.parse.service.ScaleOutlierCheck.Reason;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.IntFunction;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/**
 * CELL-226: AI/Data 기준 구현(ai-data/tests/test_outlier_set.py)의 판정 시험을 같은 값으로 옮겼다. 두 쪽 결과가 같아야 한다.
 * 키는 월(1~12)이다.
 */
class ScaleOutlierCheckTest {

    static final String OPEX = "OpEx_세부_IFRS15後";
    static final String REVENUE = "매출_세부_IFRS15後";

    static Map<Integer, String> months(int from, int to, IntFunction<String> value) {
        Map<Integer, String> row = new LinkedHashMap<>();
        for (int m = from; m <= to; m++) {
            row.put(m, value.apply(m));
        }
        return row;
    }

    static Map<Integer, String> twelve(String value) {
        return months(1, 12, m -> value);
    }

    static List<String> found(Map<Integer, String> row, String sheet) {
        return ScaleOutlierCheck.detect(row, sheet).stream().map(h -> h.key() + ":" + h.reason()).toList();
    }

    @Nested
    class 판정_규칙 {

        @Test
        void 정상_월별_금액은_이상치를_내지_않는다() {
            assertThat(found(months(1, 12, m -> String.valueOf(10000 + m * 200)), OPEX)).isEmpty();
        }

        @Test
        void 영원과_정상_규모_음수는_이상치로_오탐하지_않는다() {
            Map<Integer, String> row = months(1, 10, m -> "10000");
            row.put(11, "0");
            row.put(12, "-12000");
            assertThat(found(row, OPEX)).isEmpty();
        }

        @Test
        void 단위_혼용_1000배_오입력은_SCALE_OUTLIER로_잡는다() {
            Map<Integer, String> row = twelve("10000");
            row.put(9, "10000000");
            List<Hit<Integer>> hits = ScaleOutlierCheck.detect(row, OPEX);
            assertThat(hits).extracting(Hit::key, Hit::reason).containsExactly(org.assertj.core.groups.Tuple.tuple(9, Reason.RATIO_HIGH));
            assertThat(hits.getFirst().message())
                    .isEqualTo("같은 행 월별 중앙값(10,000천원) 대비 약 1,000배로 자릿수·단위 확인이 필요합니다: 10,000,000천원");
        }

        @Test
        void 자릿수_과다는_50배_초과만_잡고_50배_동일은_통과한다() {
            Map<Integer, String> row = twelve("5000");
            row.put(8, "250000");
            row.put(9, "250001");
            assertThat(found(row, OPEX)).containsExactly("9:RATIO_HIGH");
        }

        @Test
        void 자릿수_누락은_50분의1_미만_같은_부호만_잡는다() {
            Map<Integer, String> row = twelve("50000");
            row.put(9, "500");
            assertThat(found(row, OPEX)).containsExactly("9:RATIO_LOW");
        }

        @Test
        void 음수_행의_자릿수_과다와_같은_부호_누락을_잡는다() {
            Map<Integer, String> high = twelve("-10000");
            high.put(9, "-1000000");
            assertThat(found(high, OPEX)).containsExactly("9:RATIO_HIGH");

            Map<Integer, String> low = twelve("-50000");
            low.put(9, "-500");
            assertThat(found(low, OPEX)).containsExactly("9:RATIO_LOW");
        }

        @Test
        void OpEx_단일_월_1조원_이상은_비교_월이_적어도_절대_상한으로_잡는다() {
            List<Hit<Integer>> hits = ScaleOutlierCheck.detect(Map.of(9, "1500000000"), OPEX);
            assertThat(hits).extracting(Hit::reason).containsExactly(Reason.ABSOLUTE_CEILING);
            assertThat(hits.getFirst().message())
                    .isEqualTo("단일 월 금액이 절대 규모 상한(1,000,000,000천원) 이상입니다: 1,500,000,000천원");
        }

        @Test
        void 매출_시트_월_1조2천억원_정상_12칸은_절대_상한으로_잡지_않는다() {
            assertThat(found(twelve("1200000000"), REVENUE)).isEmpty();
        }

        @Test
        void 매출_시트에서도_상대_배수_1000배_오입력은_잡는다() {
            Map<Integer, String> row = twelve("100000");
            row.put(9, "100000000");
            assertThat(found(row, REVENUE)).containsExactly("9:RATIO_HIGH");
        }

        @Test
        void 매출_시트_극단값_1e40도_예외_없이_RATIO_HIGH로_잡는다() {
            Map<Integer, String> row = twelve("1000");
            row.put(9, "1e40");
            List<Hit<Integer>> hits = ScaleOutlierCheck.detect(row, REVENUE);
            assertThat(hits).extracting(Hit::key, Hit::reason).containsExactly(org.assertj.core.groups.Tuple.tuple(9, Reason.RATIO_HIGH));
            assertThat(hits.getFirst().message()).contains(",");
        }

        @Test
        void 자기를_뺀_0_아닌_월이_3개_미만이면_상대_배수를_건너뛴다() {
            assertThat(found(Map.of(1, "1000", 2, "1000", 3, "200000"), OPEX)).isEmpty();
        }

        @Test
        void 중앙값이_소액_기준_미만이면_상대_배수_오탐을_막는다() {
            Map<Integer, String> row = months(1, 11, m -> "50");
            row.put(12, "10000");
            assertThat(found(row, OPEX)).isEmpty();
        }

        @Test
        void 숫자가_아닌_입력은_예외_없이_건너뛴다() {
            Map<Integer, String> row = months(1, 4, m -> "10000");
            row.put(5, "abc");
            row.put(6, "1,000");
            row.put(7, "NaN");
            row.put(8, "Infinity");
            row.put(9, "TRUE");
            row.put(10, "#N/A");
            row.put(11, "");
            row.put(12, null);
            assertThat(found(row, OPEX)).isEmpty();
        }
    }

    /** 리뷰 M1·M3·Minor 1의 오탐과 계절성·분기 정산 회귀(파이썬 FalsePositiveRegressionTest). */
    @Nested
    class 오탐_회귀 {

        @Test
        void 월_1000_분기말_300000_패턴은_잡지_않는다() {
            assertThat(found(months(1, 12, m -> m % 3 == 0 ? "300000" : "1000"), OPEX)).isEmpty();
        }

        @Test
        void 상반기_1000_하반기_1000000_체제전환은_잡지_않는다() {
            assertThat(found(months(1, 12, m -> m <= 6 ? "1000" : "1000000"), OPEX)).isEmpty();
        }

        @Test
        void 양수_행의_소액_음수_환입은_RATIO_LOW로_잡지_않는다() {
            Map<Integer, String> row = months(1, 11, m -> "10000");
            row.put(12, "-100");
            assertThat(found(row, OPEX)).isEmpty();
        }

        @Test
        void 정확히_50분의1인_잔액은_RATIO_LOW로_잡지_않는다() {
            Map<Integer, String> row = months(1, 11, m -> "50000");
            row.put(12, "1000");
            assertThat(found(row, OPEX)).isEmpty();
        }

        @Test
        void 세_달_중_두_달이_오타여도_정상_칸을_반전_오탐하지_않는다() {
            assertThat(found(Map.of(1, "10000", 2, "1000000", 3, "1000000"), OPEX)).isEmpty();
        }

        @Test
        void 이대이_행에서는_RATIO_HIGH만_잡고_정상_월_RATIO_LOW는_버린다() {
            Map<Integer, String> row = new LinkedHashMap<>();
            row.put(1, "10000");
            row.put(2, "10000");
            row.put(3, "10000000");
            row.put(4, "10000000");
            assertThat(found(row, OPEX)).containsExactly("3:RATIO_HIGH", "4:RATIO_HIGH");
        }

        @Test
        void 하계_3개월_집중_집행은_오탐하지_않는다() {
            assertThat(found(months(1, 12, m -> m >= 6 && m <= 8 ? "500000" : "2000"), OPEX)).isEmpty();
        }

        @Test
        void 분기별_소액_정산_환입이_섞인_정상_행은_오탐하지_않는다() {
            String[] values = {"25000", "26000", "-200", "24000", "25500", "-150", "27000", "26500", "25000", "24500",
                "26000", "500"};
            assertThat(found(months(1, 12, m -> values[m - 1]), OPEX)).isEmpty();
        }
    }

    @Test
    void 천_단위_쉼표는_소수와_음수를_보존한다() {
        assertThat(ScaleOutlierCheck.grouped(new java.math.BigDecimal("-1234567.5"))).isEqualTo("-1,234,567.5");
        assertThat(ScaleOutlierCheck.grouped(new java.math.BigDecimal("999"))).isEqualTo("999");
    }
}
