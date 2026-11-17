package com.g1_3.cellsure.domain.parse.service;

import java.time.YearMonth;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;

import com.g1_3.cellsure.domain.parse.layout.Attachment2Layout;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook.ReadSheet;
import com.g1_3.cellsure.domain.parse.model.ValueType;

/**
 * 첨부2 한 시트를 줄(법인 블록 × 계정)과 월 칸으로 읽는다(CELL-91·129). 승인 흐름이 없어 조직·코드표 대조는 하지 않는다.
 * 연간·YoY 열과 빈 칸은 읽지 않는다. 글자로 적은 금액("△12")은 적재하되 확인 필요로 남긴다(파싱 가이드 5절).
 */
final class Attachment2Reader {

    static final String KEY_SEPARATOR = "|";
    static final String ENTITY = "entity";
    private static final Pattern YEAR = Pattern.compile("(\\d{4})");
    private static final Pattern MONTH = Pattern.compile("^(\\d{1,2})월$");

    private Attachment2Reader() {
    }

    record Result(List<ReadSheet> sheets, List<NormalizedRows.Row> rows) {

        Result {
            sheets = List.copyOf(sheets);
            rows = List.copyOf(rows);
        }
    }

    private record PeriodColumn(int index, YearMonth month, ValueType valueType) {
    }

    /** warnings에 읽기 경고를 더한다. 시트가 없거나 월 머리글을 못 찾으면 줄 없이 돌려준다. */
    static Result read(Attachment2Layout layout, Workbook workbook, List<ParseWarning> warnings) {
        Sheet sheet = workbook.getSheet(layout.sheet());
        if (sheet == null) {
            warnings.add(new ParseWarning(ParseWarningCode.SHEET_MISSING, layout.sheet(), null,
                    "첨부2 시트가 없습니다: " + layout.sheet()));
            return new Result(List.of(), List.of());
        }
        List<ReadSheet> sheets = List.of(new ReadSheet(sheet.getSheetName(), workbook.getSheetIndex(sheet)));
        List<PeriodColumn> columns = periodColumns(layout, sheet);
        if (columns.isEmpty()) {
            warnings.add(new ParseWarning(ParseWarningCode.HEADER_UNREADABLE, layout.sheet(), null,
                    "연도·성격·월 머리글을 찾지 못했습니다."));
            return new Result(sheets, List.of());
        }
        return new Result(sheets, rows(layout, sheet, columns, warnings));
    }

    private static List<PeriodColumn> periodColumns(Attachment2Layout layout, Sheet sheet) {
        Row years = sheet.getRow(layout.yearRow() - 1);
        Row kinds = sheet.getRow(layout.kindRow() - 1);
        Row months = sheet.getRow(layout.monthRow() - 1);
        if (years == null || kinds == null || months == null) {
            return List.of();
        }
        List<PeriodColumn> columns = new ArrayList<>();
        for (int index = 0; index < months.getLastCellNum(); index++) {
            periodColumn(index, CellTexts.text(years.getCell(index)), CellTexts.text(kinds.getCell(index)),
                    CellTexts.text(months.getCell(index))).ifPresent(columns::add);
        }
        return columns;
    }

    private static Optional<PeriodColumn> periodColumn(int index, String year, String kind, String month) {
        if (year == null || kind == null || month == null) {
            return Optional.empty();
        }
        Matcher y = YEAR.matcher(year);
        Matcher m = MONTH.matcher(month);
        Optional<ValueType> type = Arrays.stream(ValueType.values()).filter(t -> t.label().equals(kind)).findFirst();
        if (!y.find() || !m.matches() || type.isEmpty()) {
            return Optional.empty();
        }
        int monthNo = Integer.parseInt(m.group(1));
        if (monthNo < 1 || monthNo > 12) {
            return Optional.empty();
        }
        return Optional.of(new PeriodColumn(index, YearMonth.of(Integer.parseInt(y.group(1)), monthNo), type.get()));
    }

    /** 법인 칸(A열)이 나오면 그 아래 줄들이 그 법인 블록이다. 계정 라벨이 없는 소제목 줄(총액 기준 등)은 건너뛴다. */
    private static List<NormalizedRows.Row> rows(Attachment2Layout layout, Sheet sheet, List<PeriodColumn> columns,
            List<ParseWarning> warnings) {
        List<NormalizedRows.Row> rows = new ArrayList<>();
        String entity = null;
        for (int index = layout.firstDataRow() - 1; index <= sheet.getLastRowNum(); index++) {
            Row row = sheet.getRow(index);
            if (row == null) {
                continue;
            }
            String entityText = CellTexts.text(row, layout.entityColumn());
            entity = entityText != null ? entityText : entity;
            String label = layout.lineColumns().stream().map(column -> CellTexts.text(row, column))
                    .filter(text -> text != null).findFirst().orElse(null);
            if (entity == null || label == null) {
                continue;
            }
            rows.add(new NormalizedRows.Row(layout.sheet(), index + 1, null,
                    String.join(KEY_SEPARATOR, layout.sheet(), entity, label), label, Map.of(ENTITY, entity),
                    cells(layout, row, columns, warnings)));
        }
        return rows;
    }

    private static List<NormalizedRows.Cell> cells(Attachment2Layout layout, Row row, List<PeriodColumn> columns,
            List<ParseWarning> warnings) {
        return columns.stream()
                .map(column -> {
                    String raw = CellTexts.text(row.getCell(column.index()));
                    return raw == null ? null : NormalizedRows.normalize(layout.sheet(),
                            new ParsedCell(CellTexts.ref(row.getRowNum(), column.index()), column.month(),
                                    column.valueType(), raw), layout.unitMultiplier(), true, warnings);
                })
                .filter(cell -> cell != null)
                .toList();
    }
}
