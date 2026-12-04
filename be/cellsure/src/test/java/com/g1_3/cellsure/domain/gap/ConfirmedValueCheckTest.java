package com.g1_3.cellsure.domain.gap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck;
import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck.Change;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/** CELL-89: 승인본 대비 확정 계획·마감 실적 변동(FR-M2-18, 오류 정의서 F1~F3). 수치는 합성이다. */
class ConfirmedValueCheckTest {

    static final LocalDate MAY = LocalDate.of(2026, 5, 1);
    static final LocalDate JUNE = LocalDate.of(2026, 6, 1);

    @Test
    void 확정_계획과_마감_실적이_승인본과_다르면_변동이다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "PLAN", "100"), cell(2, "T-02", "ACTUAL", "200")),
                List.of(cell(11, "T-01", "PLAN", "120"), cell(12, "T-02", "ACTUAL", "-180")));

        assertThat(changes).extracting(c -> c.baseline().cellValueId(), c -> c.current().cellValueId())
                .containsExactly(tuple(1L, 11L), tuple(2L, 12L));
    }

    @Test
    void 추정_변경_새로_실적이_된_달_같은_값_한쪽에만_있는_줄은_변동이_아니다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "ESTIMATE", "100"), cell(2, "T-02", "ESTIMATE", "100"),
                        cell(3, "T-03", "ACTUAL", "100"), cell(4, "T-04", "ACTUAL", "100")),
                List.of(cell(11, "T-01", "ESTIMATE", "130"), cell(12, "T-02", "ACTUAL", "150"),
                        cell(13, "T-03", "ACTUAL", "100.00"), cell(15, "T-05", "ACTUAL", "100")));

        assertThat(changes).isEmpty();
    }

    @Test
    void 값을_읽지_못했거나_단위가_다르거나_키가_겹치거나_없으면_비교하지_않는다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "ACTUAL", "100"), cell(2, "T-02", "ACTUAL", "100"),
                        cell(3, "T-03", "ACTUAL", "100"), cell(4, "T-03", "ACTUAL", "100"),
                        cell(5, null, "ACTUAL", "100")),
                List.of(cell(11, "T-01", "ACTUAL", null), withUnit(cell(12, "T-02", "ACTUAL", "200"), "KRW"),
                        cell(13, "T-03", "ACTUAL", "200"), cell(15, null, "ACTUAL", "200")));

        assertThat(changes).isEmpty();
    }

    @Test
    void 같은_줄_같은_달에_계획과_실적이_함께_있어도_각각_비교한다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "PLAN", "100"), cell(2, "T-01", "ACTUAL", "200")),
                List.of(cell(11, "T-01", "PLAN", "100"), cell(12, "T-01", "ACTUAL", "230")));

        assertThat(changes).extracting(c -> c.baseline().cellValueId(), c -> c.current().cellValueId())
                .containsExactly(tuple(2L, 12L));
    }

    @Test
    void 승인본의_마감_실적이_새_파일에서_추정으로_읽혀도_값이_다르면_변동이다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "ACTUAL", "100"), cell(2, "T-02", "ACTUAL", "100")),
                List.of(cell(11, "T-01", "ESTIMATE", "130"), cell(12, "T-02", "ESTIMATE", "100")));

        assertThat(changes).singleElement().satisfies(c -> {
            assertThat(c.current().cellValueId()).isEqualTo(11L);
            assertThat(ConfirmedValueCheck.regressed(c.baseline(), c.current())).isTrue();
        });
    }

    @Test
    void 확정_계획은_추정과_짝짓지_않는다() {
        assertThat(ConfirmedValueCheck.compare(List.of(cell(1, "T-01", "PLAN", "100")),
                List.of(cell(11, "T-01", "ESTIMATE", "130")))).isEmpty();
    }

    @Test
    void 마감_실적의_마지막_월은_금액_실적_칸에서만_찾는다() {
        assertThat(ConfirmedValueCheck.lastActualMonth(List.of(cell(1, "T-01", "ACTUAL", "1"),
                at(cell(2, "T-01", "ACTUAL", "1"), JUNE), at(cell(3, "T-01", "ESTIMATE", "1"), JUNE.plusMonths(1)),
                at(cell(4, "T-01", "PLAN", "1"), JUNE.plusMonths(2)))))
                .contains(YearMonth.of(2026, 6));
        assertThat(ConfirmedValueCheck.lastActualMonth(List.of(cell(1, "T-01", "ESTIMATE", "1")))).isEmpty();
    }

    /** 12/3 PM: 차단. 재개한 과거 회차에서는 뒤 달 승인의 실적이 추정으로 읽히는 것이 정상이라 회차 월 이후 실적은 막지 않는다. */
    @Test
    void 확정_계획은_달과_무관하게_마감_실적은_회차_월_전_달만_업로드를_막는다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(at(cell(1, "T-01", "PLAN", "100"), JUNE), cell(2, "T-02", "ACTUAL", "200"),
                        at(cell(3, "T-03", "ACTUAL", "300"), JUNE)),
                List.of(at(cell(11, "T-01", "PLAN", "120"), JUNE), cell(12, "T-02", "ESTIMATE", "210"),
                        at(cell(13, "T-03", "ESTIMATE", "330"), JUNE)));

        assertThat(ConfirmedValueCheck.blocking(changes, YearMonth.from(JUNE)))
                .extracting(c -> c.current().cellValueId()).containsExactly(11L, 12L);
    }

    @Test
    void 변동_안내문은_종류와_승인본_값과_새_값을_보여_준다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "PLAN", "100.00"), cell(2, "T-02", "ACTUAL", "200")),
                List.of(cell(11, "T-01", "PLAN", "120"), cell(12, "T-02", "ESTIMATE", "-180")));

        assertThat(changes).extracting(ConfirmedValueCheck::message).containsExactly(
                "확정된 계획이 승인본과 다릅니다: 100 → 120",
                "마감된 실적이 승인본과 다릅니다(새 파일에서는 추정으로 읽음): 200 → -180");
    }

    /** 서버 QA #23: 격자(278,100)와 같게 천 단위 쉼표를 넣는다. 소수는 그대로, 음수는 앞에 -. */
    @Test
    void 변동_안내문의_숫자에_천_단위_쉼표를_넣는다() {
        List<Change> changes = ConfirmedValueCheck.compare(
                List.of(cell(1, "T-01", "PLAN", "278592"), cell(2, "T-02", "PLAN", "-1234567.50")),
                List.of(cell(11, "T-01", "PLAN", "270478"), cell(12, "T-02", "PLAN", "1234.125")));

        assertThat(changes).extracting(ConfirmedValueCheck::message).containsExactly(
                "확정된 계획이 승인본과 다릅니다: 278,592 → 270,478",
                "확정된 계획이 승인본과 다릅니다: -1,234,567.5 → 1,234.125");
    }

    private static ComparableCell at(ComparableCell cell, LocalDate month) {
        CellResponse c = cell.cell();
        return new ComparableCell(cell.businessKey(), new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(),
                c.cellValueSourceCell(), month, month.withDayOfMonth(month.lengthOfMonth()), c.cellValuePeriodKind(),
                c.cellValueValueType(), c.cellValueValueKind(), c.cellValueUnitCode(), c.cellValueNormalizedValue(),
                c.cellValueRawValue(), c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus()));
    }

    private static ComparableCell cell(long id, String businessKey, String valueType, String value) {
        return new ComparableCell(businessKey, new CellResponse(id, 1L, id, "E" + id, MAY, MAY.withDayOfMonth(31),
                "MONTH", valueType, "AMOUNT", "KRW_THOUSAND", value == null ? null : new BigDecimal(value), value,
                BigDecimal.ONE, value == null ? "NEEDS_REVIEW" : "RECOGNIZED"));
    }

    private static ComparableCell withUnit(ComparableCell cell, String unit) {
        CellResponse c = cell.cell();
        return new ComparableCell(cell.businessKey(), new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(),
                c.cellValueSourceCell(), c.cellValuePeriodStart(), c.cellValuePeriodEnd(), c.cellValuePeriodKind(),
                c.cellValueValueType(), c.cellValueValueKind(), unit, c.cellValueNormalizedValue(),
                c.cellValueRawValue(), c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus()));
    }
}
