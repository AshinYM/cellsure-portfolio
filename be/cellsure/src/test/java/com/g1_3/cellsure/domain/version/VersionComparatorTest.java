package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.DifferenceResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;
import com.g1_3.cellsure.domain.version.service.VersionComparator;

/** 잠정 행 대응 규칙(D-02)과 차이 계산을 확인한다. 수치는 합성이다. */
class VersionComparatorTest {

    static final LocalDate APR = LocalDate.of(2026, 4, 1);
    static final LocalDate MAY = LocalDate.of(2026, 5, 1);

    long nextId = 1;

    @Test
    void 같은_의미_키와_기간과_값_유형이면_짝짓고_오른쪽에서_왼쪽을_뺀다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-01:외주용역비", APR, "ESTIMATE", "100")),
                List.of(cell("T-01:외주용역비", APR, "ESTIMATE", "150")));

        assertThat(result).hasSize(1);
        assertThat(result.getFirst().delta()).isEqualByComparingTo("50");
        assertThat(result.getFirst().leftCell().cellValueNormalizedValue()).isEqualByComparingTo("100");
        assertThat(result.getFirst().rightCell().cellValueNormalizedValue()).isEqualByComparingTo("150");
    }

    @Test
    void 값이_같은_행은_결과에_없음() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-01", APR, "ESTIMATE", "100"), cell("T-02", APR, "ESTIMATE", "100.00"),
                        cell("T-03", APR, "ESTIMATE", "10")),
                List.of(cell("T-01", APR, "ESTIMATE", "100"), cell("T-02", APR, "ESTIMATE", "100"),
                        cell("T-03", APR, "ESTIMATE", "12")));

        assertThat(result).singleElement()
                .satisfies(d -> assertThat(d.delta()).isEqualByComparingTo("2"));
    }

    @Test
    void 한쪽에만_있는_칸은_반대쪽과_delta가_null이고_0으로_채우지_않는다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-01:외주용역비", APR, "ESTIMATE", "100")),
                List.of(cell("T-02:지급수수료", APR, "ESTIMATE", "200")));

        assertThat(result).hasSize(2);
        assertThat(result.get(0).rightCell()).isNull();
        assertThat(result.get(0).delta()).isNull();
        assertThat(result.get(1).leftCell()).isNull();
        assertThat(result.get(1).delta()).isNull();
    }

    @Test
    void 기간이나_값_유형이_다르면_다른_칸이다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-01", APR, "ESTIMATE", "100"), cell("T-01", MAY, "PLAN", "100")),
                List.of(cell("T-01", APR, "ACTUAL", "120"), cell("T-01", MAY, "PLAN", "90")));

        assertThat(result).hasSize(3);
        DifferenceResponse mayPlan = result.stream()
                .filter(d -> d.leftCell() != null && d.rightCell() != null).findFirst().orElseThrow();
        assertThat(mayPlan.leftCell().cellValuePeriodStart()).isEqualTo(MAY);
        assertThat(mayPlan.delta()).isEqualByComparingTo("-10");
    }

    @Test
    void 행이_이동해_원천_셀이_달라도_의미_키가_같으면_같은_항목이다() {
        CellResponse moved = withSourceCell(cell("T-03", APR, "ESTIMATE", "80").cell(), "E7");

        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-03", APR, "ESTIMATE", "50")),
                List.of(new ComparableCell("T-03", moved)));

        assertThat(result).hasSize(1);
        assertThat(result.getFirst().delta()).isEqualByComparingTo("30");
    }

    @Test
    void 의미_키가_없으면_짝짓지_않는다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell(null, APR, "ESTIMATE", "30")),
                List.of(cell(null, APR, "ESTIMATE", "30")));

        assertThat(result).hasSize(2).allSatisfy(d -> assertThat(d.delta()).isNull());
    }

    @Test
    void 한쪽에서_같은_키가_중복되면_잘못된_차이를_내지_않도록_짝짓지_않는다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-01", APR, "ESTIMATE", "100"), cell("T-01", APR, "ESTIMATE", "5")),
                List.of(cell("T-01", APR, "ESTIMATE", "150")));

        assertThat(result).hasSize(3).allSatisfy(d -> assertThat(d.delta()).isNull());
    }

    @Test
    void 단위가_다르거나_값이_없으면_delta를_계산하지_않는다() {
        ComparableCell left = cell("T-01", APR, "ESTIMATE", "100");
        ComparableCell otherUnit = new ComparableCell("T-01", withUnit(cell("T-01", APR, "ESTIMATE", "1").cell(),
                "KRW_100M"));
        ComparableCell noValue = cell("T-02", APR, "ESTIMATE", null);

        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(left, cell("T-02", APR, "ESTIMATE", "7")), List.of(otherUnit, noValue));

        assertThat(result).hasSize(2).allSatisfy(d -> {
            assertThat(d.leftCell()).isNotNull();
            assertThat(d.rightCell()).isNotNull();
            assertThat(d.delta()).isNull();
        });
    }

    @Test
    void 결과는_의미_키_기간_순서다() {
        List<DifferenceResponse> result = VersionComparator.compare(
                List.of(cell("T-02", MAY, "PLAN", "1"), cell("T-01", MAY, "PLAN", "1"),
                        cell("T-01", APR, "PLAN", "1")),
                List.of());

        assertThat(result).extracting(d -> d.leftCell().cellValuePeriodStart())
                .containsExactly(APR, MAY, MAY);
        assertThat(result.get(2).leftCell().cellValueId()).isEqualTo(1L);
    }

    private ComparableCell cell(String businessKey, LocalDate month, String valueType, String value) {
        long id = nextId++;
        return new ComparableCell(businessKey, new CellResponse(id, 1L, id, "E" + id, month,
                month.withDayOfMonth(month.lengthOfMonth()), "MONTH", valueType, "AMOUNT", "KRW_1000",
                value == null ? null : new BigDecimal(value), value, BigDecimal.ONE, "RECOGNIZED"));
    }

    private static CellResponse withSourceCell(CellResponse c, String sourceCell) {
        return new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(), sourceCell, c.cellValuePeriodStart(),
                c.cellValuePeriodEnd(), c.cellValuePeriodKind(), c.cellValueValueType(), c.cellValueValueKind(),
                c.cellValueUnitCode(), c.cellValueNormalizedValue(), c.cellValueRawValue(),
                c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus());
    }

    private static CellResponse withUnit(CellResponse c, String unitCode) {
        return new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(), c.cellValueSourceCell(),
                c.cellValuePeriodStart(), c.cellValuePeriodEnd(), c.cellValuePeriodKind(), c.cellValueValueType(),
                c.cellValueValueKind(), unitCode, c.cellValueNormalizedValue(), c.cellValueRawValue(),
                c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus());
    }
}
