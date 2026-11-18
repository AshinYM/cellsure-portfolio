package com.g1_3.cellsure.domain.parse.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.BudgetCodes;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.CodeSheets;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.OrganizationCodes;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.RowKey;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedRow;
import com.g1_3.cellsure.domain.parse.model.RowAccount;
import com.g1_3.cellsure.domain.parse.model.RowOrganization;
import com.g1_3.cellsure.domain.parse.model.ValueType;

class NormalizedRowsTest {

    static final String SHEET = "억원 시트";
    static final RowOrganization ORGANIZATION = new RowOrganization("D1", "사업부가", null, null, "T01", null);

    @Test
    void 억원_입력은_단위_배수로_천원에_맞추고_원본값은_그대로_둔다() {
        NormalizedRows.Cell cell = normalize(new BigDecimal("100000"), "1.5").cells().getFirst();

        assertThat(cell.normalizedValue()).isEqualByComparingTo("150000");
        assertThat(cell.rawValue()).isEqualTo("1.5");
        assertThat(cell.unitMultiplier()).isEqualByComparingTo("100000");
        assertThat(cell.recognized()).isTrue();
    }

    @Test
    void 수식_오류_값은_숫자가_아니라서_정규값을_비우고_경고한다() {
        List<ParseWarning> warnings = new ArrayList<>();
        NormalizedRows.Cell cell = NormalizedRows.of(layout(BigDecimal.ONE), List.of(row("#REF!")),
                Map.of("D1", 1L), warnings).getFirst().cells().getFirst();

        assertThat(cell.normalizedValue()).isNull();
        assertThat(cell.recognized()).isFalse();
        assertThat(warnings).extracting(ParseWarning::code).containsExactly(ParseWarningCode.VALUE_NOT_NUMERIC);
    }

    @Test
    void 금액_대신_미확정_표시가_있으면_숫자가_아닌_값과_구분해_경고한다() {
        List<ParseWarning> warnings = new ArrayList<>();
        ParsedRow row = new ParsedRow(SHEET, 6, ORGANIZATION, new RowAccount("B100", "계정가"), List.of(
                new ParsedCell("R6", YearMonth.of(2026, 1), ValueType.PLAN, "미정"),
                new ParsedCell("S6", YearMonth.of(2026, 2), ValueType.PLAN, "tbd"),
                new ParsedCell("T6", YearMonth.of(2026, 3), ValueType.PLAN, "1,200원")));

        NormalizedRows.of(layout(BigDecimal.ONE), List.of(row), Map.of("D1", 1L), warnings);

        assertThat(warnings).extracting(ParseWarning::code).containsExactly(ParseWarningCode.VALUE_UNDECIDED,
                ParseWarningCode.VALUE_UNDECIDED, ParseWarningCode.VALUE_NOT_NUMERIC);
    }

    @Test
    void 앱에_없는_조직은_한_번만_경고하고_그_줄은_확인_필요다() {
        List<ParseWarning> warnings = new ArrayList<>();
        List<NormalizedRows.Row> rows = NormalizedRows.of(layout(BigDecimal.ONE),
                List.of(row("1"), new ParsedRow(SHEET, 7, ORGANIZATION, new RowAccount("B200", "계정나"),
                        List.of(new ParsedCell("R7", YearMonth.of(2026, 1), ValueType.PLAN, "2")))),
                Map.of(), warnings);

        assertThat(rows).allSatisfy(row -> assertThat(row.organizationId()).isNull());
        assertThat(rows).flatExtracting(NormalizedRows.Row::cells).noneMatch(NormalizedRows.Cell::recognized);
        assertThat(warnings).extracting(ParseWarning::code).containsExactly(ParseWarningCode.ORGANIZATION_NOT_FOUND);
    }

    @Test
    void 줄_키는_두_칸_뒤에_더할_칸의_원문을_붙이고_그것까지_같아야_겹친다() {
        List<ParseWarning> warnings = new ArrayList<>();
        List<NormalizedRows.Row> rows = NormalizedRows.of(layout(BigDecimal.ONE, List.of("H")),
                List.of(keyed(6, "P-1"), keyed(7, "P-2"), keyed(8, ""), keyed(9, "")), Map.of("D1", 1L), warnings);

        assertThat(rows).extracting(NormalizedRows.Row::businessKey).containsExactly(SHEET + "|T01|B100|P-1",
                SHEET + "|T01|B100|P-2", SHEET + "|T01|B100|", SHEET + "|T01|B100|");
        assertThat(warnings).extracting(ParseWarning::code, ParseWarning::cell).containsExactly(
                tuple(ParseWarningCode.DUPLICATE_ROW_KEY, "F8"), tuple(ParseWarningCode.DUPLICATE_ROW_KEY, "F9"));
    }

    @Test
    void 더할_칸이_없는_예전_양식_개정은_두_칸만으로_키를_만든다() {
        // 그 개정으로 읽은 줄에는 더할 칸 원문이 없다.
        NormalizedRows.Row row = NormalizedRows.of(layout(BigDecimal.ONE), List.of(row("1")),
                Map.of("D1", 1L), new ArrayList<>()).getFirst();

        assertThat(row.businessKey()).isEqualTo(SHEET + "|T01|B100");
    }

    private static ParsedRow keyed(int sourceRow, String executionCode) {
        return new ParsedRow(SHEET, sourceRow, ORGANIZATION, new RowAccount("B100", "계정가"),
                List.of(new ParsedCell("R" + sourceRow, YearMonth.of(2026, 1), ValueType.PLAN, "1")),
                List.of(executionCode));
    }

    private static NormalizedRows.Row normalize(BigDecimal multiplier, String raw) {
        return NormalizedRows.of(layout(multiplier), List.of(row(raw)), Map.of("D1", 1L), new ArrayList<>()).getFirst();
    }

    private static ParsedRow row(String raw) {
        return new ParsedRow(SHEET, 6, ORGANIZATION, new RowAccount("B100", "계정가"),
                List.of(new ParsedCell("R6", YearMonth.of(2026, 1), ValueType.PLAN, raw)));
    }

    private static TemplateLayout layout(BigDecimal multiplier) {
        return layout(multiplier, null);
    }

    private static TemplateLayout layout(BigDecimal multiplier, List<String> extraKeyColumns) {
        return new TemplateLayout("TEST",
                new CodeSheets(new OrganizationCodes("조직코드", 3, "A", "B", "C", "D", "E", "F"),
                        new BudgetCodes("예산코드", 3, "A", "C")),
                null,
                List.of(new DataSheet(SHEET, 4, 5, 6, RowKey.TEAM_BUDGET_CODE, "F", "J", null, null, multiplier, null,
                        extraKeyColumns)));
    }
}
