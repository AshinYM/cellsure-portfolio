package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedRow;
import com.g1_3.cellsure.domain.parse.model.RowAccount;
import com.g1_3.cellsure.domain.parse.model.RowOrganization;

/**
 * 해석 결과를 적재할 값으로 바꾼다(FR-M1-08·13, DR-01, AD-01·09).
 * - 금액은 셀의 실제 값을 읽고(음수 그대로) 시트의 단위 배수로 천원에 맞춘다.
 * - 값이 있는 줄의 빈 칸은 0으로 두되 원본값은 비워 원래 0과 구분한다. 값이 없는 줄은 파서가 이미 뺐다.
 * - 조직은 줄의 사업부코드로 찾고(11/13 결정), 코드는 차원(dimensions)에 남긴다.
 * - 조직·계정·숫자 중 하나라도 정하지 못한 칸은 확인 필요(NEEDS_REVIEW)다.
 */
final class NormalizedRows {

    static final String UNIT_CODE = "KRW_THOUSAND";
    /** 줄 차원(dimensions)에 남기는 사업부코드 키 */
    static final String DIVISION_CODE = "division_code";
    private static final String KEY_SEPARATOR = "|";
    /** 금액 대신 적는 미확정 표시(대문자로 비교). shortcut: 현업 표기 목록이 없어 흔한 표기만 본다, 실제 사례가 모이면 늘린다. */
    private static final List<String> UNDECIDED_MARKS = List.of("미정", "미확정", "TBD", "추후", "검토중", "검토 중", "?");

    static final String DETAIL = "DETAIL";
    static final String MONTH = "MONTH";
    static final String AMOUNT = "AMOUNT";

    /** rowRole은 ERD data_rows.data_row_row_role(DETAIL·SUBTOTAL·TOTAL)이다. */
    record Row(String sheet, int sourceRow, Long organizationId, String businessKey, String accountKey,
            String rowRole, Map<String, String> dimensions, List<Cell> cells) {

        Row {
            dimensions = Map.copyOf(dimensions);
            cells = List.copyOf(cells);
        }
    }

    /** periodKind(MONTH·YEAR)·valueKind(AMOUNT·RATIO)·unitCode는 ERD cell_values 같은 이름 컬럼이다. 기간 없는 금액은 기간이 null이다. */
    record Cell(String sourceCell, LocalDate periodStart, LocalDate periodEnd, String periodKind, String valueType,
            String valueKind, String unitCode, String rawValue, BigDecimal normalizedValue, BigDecimal unitMultiplier,
            boolean recognized, boolean candidate) {

        /** 첨부2·3 칸은 모두 인식률 후보다. */
        Cell(String sourceCell, LocalDate periodStart, LocalDate periodEnd, String periodKind, String valueType,
                String valueKind, String unitCode, String rawValue, BigDecimal normalizedValue,
                BigDecimal unitMultiplier, boolean recognized) {
            this(sourceCell, periodStart, periodEnd, periodKind, valueType, valueKind, unitCode, rawValue,
                    normalizedValue, unitMultiplier, recognized, true);
        }
    }

    private NormalizedRows() {
    }

    /** organizationIdsByKey: organizations.organization_key → organization_id. warnings에 적재 경고를 더한다. */
    static List<Row> of(TemplateLayout layout, List<ParsedRow> parsedRows, Map<String, Long> organizationIdsByKey,
            List<ParseWarning> warnings) {
        Map<String, DataSheet> sheets = layout.dataSheets().stream()
                .collect(Collectors.toMap(DataSheet::sheet, sheet -> sheet));
        Map<String, List<ParsedRow>> rowsByKey = parsedRows.stream().collect(Collectors.groupingBy(
                parsed -> rowKey(parsed, sheets.get(parsed.sheet())), LinkedHashMap::new, Collectors.toList()));
        Set<String> missingOrganizations = new HashSet<>();
        List<Row> rows = new ArrayList<>();
        for (ParsedRow parsed : parsedRows) {
            DataSheet sheet = sheets.get(parsed.sheet());
            Long organizationId = organizationId(parsed, organizationIdsByKey, missingOrganizations, warnings);
            String businessKey = rowKey(parsed, sheet);
            warnDuplicate(parsed, sheet, businessKey, rowsByKey.get(businessKey), warnings);
            String accountKey = parsed.account().accountName();
            boolean rowKnown = organizationId != null && accountKey != null;
            List<Cell> cells = parsed.cells().stream()
                    .map(cell -> normalize(parsed.sheet(), cell, sheet.unitMultiplier(), rowKnown, warnings))
                    .toList();
            rows.add(new Row(parsed.sheet(), parsed.sourceRow(), organizationId, businessKey, accountKey, DETAIL,
                    dimensions(parsed.organization(), parsed.account()), cells));
        }
        return List.copyOf(rows);
    }

    /** 줄의 사업부코드 목록. 조직을 한 번에 찾을 때 쓴다. */
    static Set<String> divisionCodes(List<ParsedRow> rows) {
        return rows.stream().map(row -> row.organization().divisionCode()).filter(Objects::nonNull)
                .collect(Collectors.toUnmodifiableSet());
    }

    private static Long organizationId(ParsedRow row, Map<String, Long> organizationIdsByKey,
            Set<String> missingOrganizations, List<ParseWarning> warnings) {
        String divisionCode = row.organization().divisionCode();
        if (divisionCode == null) {
            return null;
        }
        Long id = organizationIdsByKey.get(divisionCode);
        if (id == null && missingOrganizations.add(divisionCode)) {
            warnings.add(new ParseWarning(ParseWarningCode.ORGANIZATION_NOT_FOUND, row.sheet(), null,
                    "등록되지 않은 조직입니다: " + divisionCode));
        }
        return id;
    }

    /**
     * OpEx는 시트|팀코드|예산코드, 매출은 시트|조직명|관리분류에 extra_key_columns 원문을 붙인다.
     * 첨부1 양식 설정으로는 OpEx 시트|팀Code|예산Code|실행과제Code, 매출 시트|A|B|C|D다(GD-9, 11/18 PM 결정).
     */
    private static String rowKey(ParsedRow row, DataSheet sheet) {
        List<String> parts = new ArrayList<>();
        parts.add(row.sheet());
        switch (sheet.rowKey()) {
            case TEAM_BUDGET_CODE -> {
                parts.add(Objects.toString(row.organization().teamCode(), ""));
                parts.add(Objects.toString(row.account().budgetCode(), ""));
            }
            case ORGANIZATION_ACCOUNT_LABEL -> {
                parts.add(Objects.toString(row.organization().divisionName(), ""));
                parts.add(Objects.toString(row.account().accountName(), ""));
            }
        }
        parts.addAll(row.keyTexts());
        return String.join(KEY_SEPARATOR, parts);
    }

    /**
     * 시트 안에서 키가 겹치면 겹친 줄마다 위치와 키를 확인 필요로 남긴다(AI/Data 결정 11/16).
     * 키는 그대로 두어 버전 비교·갭 계산이 모호한 줄을 짝짓지 않게 한다. 확정 키(GD-9)로도 겹치면 E11이다.
     */
    private static void warnDuplicate(ParsedRow row, DataSheet sheet, String key, List<ParsedRow> sameKey,
            List<ParseWarning> warnings) {
        if (sameKey.size() < 2) {
            return;
        }
        String sourceRows = sameKey.stream().map(r -> String.valueOf(r.sourceRow())).collect(Collectors.joining("·"));
        String keyColumn = sheet.teamCodeColumn() != null ? sheet.teamCodeColumn() : sheet.organizationNameColumn();
        warnings.add(new ParseWarning(ParseWarningCode.DUPLICATE_ROW_KEY, row.sheet(),
                CellTexts.ref(row.sourceRow() - 1, keyColumn), "같은 줄 키가 " + sourceRows + "행에 겹칩니다: " + key));
    }

    private static boolean undecided(String raw) {
        String upper = raw.toUpperCase(Locale.ROOT);
        return UNDECIDED_MARKS.stream().anyMatch(upper::contains);
    }

    static Cell normalize(String sheet, ParsedCell cell, BigDecimal multiplier, boolean rowKnown,
            List<ParseWarning> warnings) {
        Cell normalized = cell(sheet, cell.cell(), cell.period().atDay(1), cell.period().atEndOfMonth(), MONTH,
                cell.valueType().name(), AMOUNT, UNIT_CODE, cell.rawValue() == null ? "0" : cell.rawValue(), multiplier,
                warnings);
        return new Cell(normalized.sourceCell(), normalized.periodStart(), normalized.periodEnd(), MONTH,
                normalized.valueType(), AMOUNT, UNIT_CODE, cell.rawValue(), normalized.normalizedValue(), multiplier,
                rowKnown && normalized.recognized(), cell.candidate());
    }

    /** 칸 하나를 정규값으로 바꾼다. 숫자가 아니면 정규값을 비우고 확인 필요로 경고한다. raw는 null이 아니다. */
    static Cell cell(String sheet, String sourceCell, LocalDate periodStart, LocalDate periodEnd, String periodKind,
            String valueType, String valueKind, String unitCode, String raw, BigDecimal multiplier,
            List<ParseWarning> warnings) {
        BigDecimal number = number(raw);
        if (number == null) {
            warnings.add(undecided(raw)
                    ? new ParseWarning(ParseWarningCode.VALUE_UNDECIDED, sheet, sourceCell, "미확정 값입니다.")
                    : new ParseWarning(ParseWarningCode.VALUE_NOT_NUMERIC, sheet, sourceCell, "숫자가 아닌 값입니다."));
        }
        return new Cell(sourceCell, periodStart, periodEnd, periodKind, valueType, valueKind, unitCode, raw,
                number == null ? null : number.multiply(multiplier), multiplier, number != null);
    }

    /** 셀에 저장된 숫자만 숫자로 본다. "(1,000)"처럼 글자로 적은 값은 표시 서식이 아니라 글자라 숫자로 바꾸지 않는다. */
    static BigDecimal number(String raw) {
        try {
            return new BigDecimal(raw);
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static Map<String, String> dimensions(RowOrganization organization, RowAccount account) {
        Map<String, String> dimensions = new LinkedHashMap<>();
        Stream.of(
                Map.entry(DIVISION_CODE, Objects.toString(organization.divisionCode(), "")),
                Map.entry("division_name", Objects.toString(organization.divisionName(), "")),
                Map.entry("headquarters_code", Objects.toString(organization.headquartersCode(), "")),
                Map.entry("headquarters_name", Objects.toString(organization.headquartersName(), "")),
                Map.entry("team_code", Objects.toString(organization.teamCode(), "")),
                Map.entry("team_name", Objects.toString(organization.teamName(), "")),
                Map.entry("budget_code", Objects.toString(account.budgetCode(), "")))
                .filter(entry -> !entry.getValue().isEmpty())
                .forEach(entry -> dimensions.put(entry.getKey(), entry.getValue()));
        return dimensions;
    }
}
