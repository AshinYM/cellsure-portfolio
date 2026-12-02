package com.g1_3.cellsure.domain.gap;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.gap.entity.ChangeKind;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.service.GapCellDraft;
import com.g1_3.cellsure.domain.gap.service.GapEngine;
import com.g1_3.cellsure.domain.gap.service.GapPolicy;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 갭 규칙 확인. 정책은 ai-data/threshold_profile.json SYN-01(금액 20,000천원, 증감률 5%, OR)이고 수치는 합성이다.
 */
class GapEngineTest {

    static final GapPolicy SYN_01 = new GapPolicy(new BigDecimal("0.05"), new BigDecimal("20000"), "OR");
    static final LocalDate MAY = LocalDate.of(2026, 5, 1);

    long nextId = 1;

    @Test
    void 기획서_예시_계획100_승인140_신규150이면_계획_대비_50_추정_변경_10이다() {
        // FR-M2-08 예시. 단위는 천원이고 임계가 없는 정책으로 차이만 본다.
        GapPolicy off = new GapPolicy(null, null, "OR");
        List<ComparableCell> current = List.of(cell("T-01", "ESTIMATE", "150"));

        GapCellDraft plan = only(GapEngine.compare(ComparisonKind.PLAN_VS_CURRENT,
                List.of(cell("T-01", "PLAN", "100")), current, off));
        GapCellDraft previous = only(GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT,
                List.of(cell("T-01", "ESTIMATE", "140")), current, off));

        assertThat(plan.deltaValue()).isEqualByComparingTo("50");
        assertThat(plan.deltaRate()).isEqualByComparingTo("0.5");
        assertThat(previous.deltaValue()).isEqualByComparingTo("10");
        assertThat(plan.exceedsThreshold()).isFalse();
    }

    @Test
    void 금액_기준만_넘어도_OR이면_갭이다() {
        GapCellDraft draft = only(previous("1000000", "1025000")); // +25,000천원, 2.5%

        assertThat(draft.changeKind()).isEqualTo(ChangeKind.CHANGED);
        assertThat(draft.exceedsThreshold()).isTrue();
    }

    @Test
    void 증감률_기준만_넘어도_OR이면_갭이다() {
        GapCellDraft draft = only(previous("100000", "110000")); // +10,000천원, 10%

        assertThat(draft.exceedsThreshold()).isTrue();
    }

    @Test
    void 두_기준_모두_못_넘으면_갭이_아니지만_변동은_기록한다() {
        GapCellDraft draft = only(previous("100000", "103000")); // +3,000천원, 3%

        assertThat(draft.deltaValue()).isEqualByComparingTo("3000");
        assertThat(draft.exceedsThreshold()).isFalse();
    }

    @Test
    void 경계값은_초과로_판정해_임계와_같으면_갭이_아니다() {
        // PM 결정 11/12(AI/Data 형식확정메모 v0.2 1장 8): abs(변동) > 임계
        assertThat(only(previous("1000000", "1020000")).exceedsThreshold()).isFalse(); // 정확히 20,000천원, 2%
        assertThat(only(previous("1000000", "1020001")).exceedsThreshold()).isTrue(); // 20,001천원
        assertThat(only(previous("100", "105")).exceedsThreshold()).isFalse(); // 정확히 5%
        assertThat(only(previous("1000", "1051")).exceedsThreshold()).isTrue(); // 5.1%
        assertThat(only(previous("1000000", "980000")).exceedsThreshold()).isFalse(); // -20,000천원도 같음
    }

    @Test
    void AND면_두_기준을_모두_넘어야_한다() {
        GapPolicy and = new GapPolicy(new BigDecimal("0.05"), new BigDecimal("20000"), "AND");

        assertThat(only(previous("1000000", "1025000", and)).exceedsThreshold()).isFalse(); // 2.5%
        assertThat(only(previous("200000", "230000", and)).exceedsThreshold()).isTrue(); // 15%, 30,000
    }

    @Test
    void 꺼진_기준은_보지_않는다() {
        GapPolicy amountOnly = new GapPolicy(null, new BigDecimal("20000"), "AND");

        assertThat(only(previous("100", "200", amountOnly)).exceedsThreshold()).isFalse(); // 100%지만 금액 100
    }

    @Test
    void 기준값이_0이면_증감률은_없고_금액_기준만_본다() {
        GapCellDraft draft = only(previous("0", "30000"));

        assertThat(draft.deltaRate()).isNull();
        assertThat(draft.exceedsThreshold()).isTrue();
    }

    @Test
    void 기준값이_음수면_증감률은_없고_음수_추정_자체는_정상이다() {
        GapCellDraft draft = only(previous("-50000", "-48000"));

        assertThat(draft.changeKind()).isEqualTo(ChangeKind.CHANGED);
        assertThat(draft.deltaRate()).isNull();
        assertThat(draft.exceedsThreshold()).isFalse(); // 금액 2,000천원
    }

    @Test
    void AND여도_증감률을_쓸_수_없는_칸은_금액만으로_판정한다() {
        GapPolicy and = new GapPolicy(new BigDecimal("0.05"), new BigDecimal("20000"), "AND");

        assertThat(only(previous("0", "30000", and)).exceedsThreshold()).isTrue();
    }

    @Test
    void 새로_생긴_줄은_ADDED이고_새_값으로_금액_기준을_적용한다() {
        GapCellDraft draft = only(GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT, List.of(),
                List.of(cell("T-NEW", "ESTIMATE", "30000")), SYN_01));

        assertThat(draft.changeKind()).isEqualTo(ChangeKind.ADDED);
        assertThat(draft.baselineCellValueId()).isNull();
        assertThat(draft.deltaValue()).isEqualByComparingTo("30000");
        assertThat(draft.deltaRate()).isNull();
        assertThat(draft.exceedsThreshold()).isTrue();
    }

    @Test
    void 없어진_줄은_REMOVED이고_기준_값의_음수가_차이다() {
        GapCellDraft draft = only(GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT,
                List.of(cell("T-OLD", "ESTIMATE", "5000")), List.of(), SYN_01));

        assertThat(draft.changeKind()).isEqualTo(ChangeKind.REMOVED);
        assertThat(draft.currentCellValueId()).isNull();
        assertThat(draft.deltaValue()).isEqualByComparingTo("-5000");
        assertThat(draft.exceedsThreshold()).isFalse();
    }

    @Test
    void 부호가_바뀌면_증감률은_기록만_하고_판정에_쓰지_않는다() {
        GapCellDraft draft = only(previous("10000", "-1000")); // -110%, 금액 11,000

        assertThat(draft.changeKind()).isEqualTo(ChangeKind.SIGN_CHANGED);
        assertThat(draft.deltaRate()).isEqualByComparingTo("-1.1");
        assertThat(draft.exceedsThreshold()).isFalse();
    }

    @Test
    void 바뀌지_않은_칸은_남기지_않는다() {
        assertThat(previousAll("100", "100")).isEmpty();
    }

    @Test
    void 계획_대비는_기준의_계획과_새_제출의_추정_실적만_비교한다() {
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PLAN_VS_CURRENT,
                List.of(cell("T-01", "PLAN", "100"), cell("T-02", "ESTIMATE", "100")),
                List.of(cell("T-01", "ACTUAL", "120"), cell("T-02", "PLAN", "300")),
                new GapPolicy(null, null, "OR"));

        assertThat(drafts).singleElement().satisfies(d -> {
            assertThat(d.matchKey()).startsWith("T-01|");
            assertThat(d.deltaValue()).isEqualByComparingTo("20");
        });
    }

    @Test
    void 계획_대비는_계획이_없는_기간의_칸을_새로_생긴_줄로_잡지_않는다() {
        // 첨부1의 '25 실적 블록: 연초 계획은 '26만 있어 '25 실적 칸은 짝이 없다(AI/Data 확인 11/16).
        // 같은 기간 안에서 새로 생긴 줄은 그대로 ADDED다.
        LocalDate lastYear = MAY.minusYears(1);
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PLAN_VS_CURRENT,
                List.of(cell("T-01", "PLAN", "100")),
                List.of(cell("T-01", "ACTUAL", "100"), cellIn("T-01", lastYear, "ACTUAL", "90000"),
                        cell("T-NEW", "ESTIMATE", "30000")),
                SYN_01);

        assertThat(drafts).singleElement().satisfies(d -> {
            assertThat(d.matchKey()).startsWith("T-NEW|");
            assertThat(d.changeKind()).isEqualTo(ChangeKind.ADDED);
        });
    }

    @Test
    void 계획_대비는_새_제출에_없는_기간의_계획_칸을_없어진_줄로_잡지_않는다() {
        // 첨부1의 '27 계획 블록: 새 제출에 '27 추정·실적이 없으면 짝이 없다(합성 시연 확인 11/17).
        // 같은 기간 안에서 없어진 줄은 그대로 REMOVED다.
        LocalDate nextYear = MAY.plusYears(1);
        // 다른 시트(T-02)에 '27 추정이 있어도 T-01 줄의 '27 계획은 짝이 없다(줄 단위로 본다).
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PLAN_VS_CURRENT,
                List.of(cell("T-01", "PLAN", "100"), cellIn("T-01", nextYear, "PLAN", "90000"),
                        cell("T-02", "PLAN", "100"), cellIn("T-02", nextYear, "PLAN", "100"),
                        cell("T-OLD", "PLAN", "30000")),
                List.of(cell("T-01", "ESTIMATE", "100"), cell("T-02", "ESTIMATE", "100"),
                        cellIn("T-02", nextYear, "ESTIMATE", "100")),
                SYN_01);

        assertThat(drafts).singleElement().satisfies(d -> {
            assertThat(d.matchKey()).startsWith("T-OLD|");
            assertThat(d.changeKind()).isEqualTo(ChangeKind.REMOVED);
        });
    }

    @Test
    void 추정_변경은_추정과_대응하는_실적만_갭으로_본다() {
        // 확정 실적 변동은 오류 의심군이다(FR-M2-18). 추정 → 실적 확정 차이만 갭이다.
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT,
                List.of(cell("T-01", "ACTUAL", "100"), cell("T-02", "ESTIMATE", "100")),
                List.of(cell("T-01", "ACTUAL", "130"), cell("T-02", "ACTUAL", "130"),
                        cell("T-NEW", "ACTUAL", "130")),
                new GapPolicy(null, null, "OR"));

        assertThat(drafts).singleElement().satisfies(d -> assertThat(d.matchKey()).startsWith("T-02|"));
    }

    @Test
    void 기준에서_실적이던_칸은_새로_생긴_줄로_잡지_않고_실적이_사라져도_없어진_줄로_잡지_않는다() {
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT,
                List.of(cell("T-01", "ACTUAL", "100"), cell("T-02", "ACTUAL", "100")),
                List.of(cell("T-01", "ACTUAL", "100")), SYN_01);

        assertThat(drafts).isEmpty();
    }

    @Test
    void 의미_키_없음_중복_값_없음_단위_불일치_금액_아님은_짝짓지_않는다() {
        ComparableCell otherUnit = new ComparableCell("T-04", withUnit(cell("T-04", "ESTIMATE", "999").cell()));
        ComparableCell ratio = new ComparableCell("T-05", asRatio(cell("T-05", "ESTIMATE", "0.9").cell()));
        List<GapCellDraft> drafts = GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT,
                List.of(cell(null, "ESTIMATE", "1"), cell("T-02", "ESTIMATE", "1"), cell("T-02", "ESTIMATE", "2"),
                        cell("T-03", "ESTIMATE", "1"), cell("T-04", "ESTIMATE", "1"),
                        new ComparableCell("T-05", asRatio(cell("T-05", "ESTIMATE", "0.1").cell()))),
                List.of(cell(null, "ESTIMATE", "9"), cell("T-02", "ESTIMATE", "9"),
                        cell("T-03", "ESTIMATE", null), otherUnit, ratio),
                SYN_01);

        assertThat(drafts).isEmpty();
    }

    private List<GapCellDraft> previous(String baseline, String current) {
        return previous(baseline, current, SYN_01);
    }

    private List<GapCellDraft> previous(String baseline, String current, GapPolicy policy) {
        return GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT, List.of(cell("T-01", "ESTIMATE", baseline)),
                List.of(cell("T-01", "ESTIMATE", current)), policy);
    }

    private List<GapCellDraft> previousAll(String baseline, String current) {
        return previous(baseline, current, SYN_01);
    }

    private static GapCellDraft only(List<GapCellDraft> drafts) {
        assertThat(drafts).hasSize(1);
        return drafts.getFirst();
    }

    private ComparableCell cell(String businessKey, String valueType, String value) {
        return cellIn(businessKey, MAY, valueType, value);
    }

    private ComparableCell cellIn(String businessKey, LocalDate month, String valueType, String value) {
        long id = nextId++;
        return new ComparableCell(businessKey, new CellResponse(id, 1L, id, "E" + id, month,
                month.withDayOfMonth(month.lengthOfMonth()),
                "MONTH", valueType, "AMOUNT", "KRW_THOUSAND", value == null ? null : new BigDecimal(value), value,
                BigDecimal.ONE, "RECOGNIZED"));
    }

    private static CellResponse withUnit(CellResponse c) {
        return new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(), c.cellValueSourceCell(),
                c.cellValuePeriodStart(), c.cellValuePeriodEnd(), c.cellValuePeriodKind(), c.cellValueValueType(),
                c.cellValueValueKind(), "KRW", c.cellValueNormalizedValue(), c.cellValueRawValue(),
                c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus());
    }

    private static CellResponse asRatio(CellResponse c) {
        return new CellResponse(c.cellValueId(), c.parseRunId(), c.dataRowId(), c.cellValueSourceCell(),
                c.cellValuePeriodStart(), c.cellValuePeriodEnd(), c.cellValuePeriodKind(), c.cellValueValueType(),
                "RATIO", c.cellValueUnitCode(), c.cellValueNormalizedValue(), c.cellValueRawValue(),
                c.cellValueUnitMultiplier(), c.cellValueRecognitionStatus());
    }
}
