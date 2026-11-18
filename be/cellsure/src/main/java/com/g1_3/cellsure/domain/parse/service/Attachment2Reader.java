package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;

import com.g1_3.cellsure.domain.parse.layout.Attachment2Layout;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook.ReadSheet;
import com.g1_3.cellsure.domain.parse.model.ValueType;

/**
 * 첨부2 시트들을 줄(구역 × 계정 계층)과 월 칸으로 읽는다(CELL-91·129). 승인 흐름이 없어 조직·코드표 대조는 하지 않는다.
 * 빈 칸은 읽지 않고, 글자로 적은 금액("△12")은 적재하되 확인 필요로 남긴다(파싱 가이드 5절).
 * 연간 칸은 적재하지 않고 월 합계와 맞는지만 본다(연간에 수식이 없는 블록이 있다, 가이드 7절 함정 1).
 */
final class Attachment2Reader {

    static final String SECTION = "section";
    static final String PATH = "path";
    private static final String ANNUAL = "연간";

    private Attachment2Reader() {
    }

    private record PeriodColumn(int index, YearMonth month, ValueType valueType) {
    }

    /** 연간 칸과 그 오른쪽 월 칸들 */
    private record SumGroup(int totalColumn, List<Integer> monthColumns) {
    }

    private record Header(List<PeriodColumn> periods, List<SumGroup> groups) {
    }

    /** warnings에 읽기 경고를 더한다. 없는 시트·머리글을 못 찾은 시트는 경고하고 건너뛴다. */
    static FormCells.Read read(Attachment2Layout layout, Workbook workbook, List<ParseWarning> warnings) {
        List<ReadSheet> sheets = new ArrayList<>();
        List<NormalizedRows.Row> rows = new ArrayList<>();
        for (Attachment2Layout.Sheet config : layout.sheets()) {
            Optional<Sheet> found = FormCells.sheet(workbook, config.sheet());
            if (found.isEmpty()) {
                warnings.add(new ParseWarning(ParseWarningCode.SHEET_MISSING, config.sheet(), null,
                        "시트가 없습니다: " + config.sheet()));
                continue;
            }
            Sheet sheet = found.get();
            int headerFirstRow = Math.min(config.yearRow(), Math.min(config.kindRow(), config.monthRow()));
            sheets.add(new ReadSheet(sheet.getSheetName(), workbook.getSheetIndex(sheet),
                    SheetDisplays.read(sheet, headerFirstRow, config.firstDataRow())));
            Header header = header(config, sheet);
            if (header.periods().isEmpty()) {
                warnings.add(new ParseWarning(ParseWarningCode.HEADER_UNREADABLE, sheet.getSheetName(), null,
                        "연도·성격·월 머리글을 찾지 못했습니다."));
                continue;
            }
            rows.addAll(rows(layout.unitMultiplier(), config, sheet, header, warnings));
        }
        return new FormCells.Read(sheets, rows);
    }

    /** 연도·성격은 블록 첫 칸에만 있을 수 있어 오른쪽으로 이어 쓴다. 글자를 못 읽으면 그 블록은 기간이 아니다. */
    private static Header header(Attachment2Layout.Sheet config, Sheet sheet) {
        Row years = sheet.getRow(config.yearRow() - 1);
        Row kinds = sheet.getRow(config.kindRow() - 1);
        Row months = sheet.getRow(config.monthRow() - 1);
        if (years == null || kinds == null || months == null) {
            return new Header(List.of(), List.of());
        }
        List<PeriodColumn> periods = new ArrayList<>();
        List<SumGroup> groups = new ArrayList<>();
        Integer year = null;
        ValueType kind = null;
        for (int index = 0; index < months.getLastCellNum(); index++) {
            String yearText = CellTexts.text(years.getCell(index));
            String kindText = CellTexts.text(kinds.getCell(index));
            String monthText = CellTexts.text(months.getCell(index));
            year = yearText == null ? year : FormCells.year(yearText).orElse(null);
            kind = kindText == null ? kind : valueType(kindText);
            if (ANNUAL.equals(monthText)) {
                groups.add(new SumGroup(index, new ArrayList<>()));
                continue;
            }
            Optional<Integer> month = FormCells.month(monthText);
            if (month.isPresent() && year != null && kind != null) {
                periods.add(new PeriodColumn(index, YearMonth.of(year, month.get()), kind));
                if (!groups.isEmpty()) {
                    groups.getLast().monthColumns().add(index);
                }
            }
        }
        // YoY처럼 월 칸이 없는 "연간" 열은 합계 검사 대상이 아니다.
        return new Header(periods, groups.stream().filter(group -> !group.monthColumns().isEmpty())
                .map(group -> new SumGroup(group.totalColumn(), List.copyOf(group.monthColumns()))).toList());
    }

    private static ValueType valueType(String label) {
        return Arrays.stream(ValueType.values()).filter(type -> type.label().equals(label)).findFirst().orElse(null);
    }

    /** 구역 칸이 나오면 그 아래가 그 구역이다. 계정 라벨이 없고 기간 값도 없는 줄(소제목·빈 줄)은 건너뛴다. */
    private static List<NormalizedRows.Row> rows(BigDecimal multiplier, Attachment2Layout.Sheet config, Sheet sheet,
            Header header, List<ParseWarning> warnings) {
        String name = sheet.getSheetName();
        List<NormalizedRows.Row> rows = new ArrayList<>();
        Set<String> seenKeys = new HashSet<>();
        String section = config.defaultSection();
        String[] ancestors = new String[config.lineColumns().size()];
        for (int index = config.firstDataRow() - 1; index <= sheet.getLastRowNum(); index++) {
            Row row = sheet.getRow(index);
            if (row == null) {
                continue;
            }
            String sectionText = CellTexts.text(row, config.sectionColumn());
            if (sectionText != null && (config.sectionPrefix() == null || sectionText.startsWith(config.sectionPrefix()))) {
                section = config.sectionPrefix() == null ? sectionText
                        : sectionText.substring(config.sectionPrefix().length()).strip();
                Arrays.fill(ancestors, null);
                continue;
            }
            String label = label(config, row, ancestors);
            String path = Arrays.stream(ancestors).filter(Objects::nonNull).collect(Collectors.joining(FormCells.PATH_SEPARATOR));
            boolean ratio = label != null && config.ratioLabels().contains(label);
            List<NormalizedRows.Cell> cells = header.periods().stream()
                    .map(period -> ratio
                            ? FormCells.ratio(name, row, period.index(), period.month().atDay(1),
                                    period.month().atEndOfMonth(), period.valueType().name(), warnings)
                            : FormCells.amount(name, row, period.index(), period.month().atDay(1),
                                    period.month().atEndOfMonth(), NormalizedRows.MONTH, period.valueType().name(),
                                    multiplier, warnings))
                    .filter(Objects::nonNull)
                    .toList();
            if (label == null && cells.isEmpty()) {
                continue;
            }
            if (!ratio) {
                header.groups().forEach(group -> FormCells.checkSum(name, row, group.totalColumn(),
                        group.monthColumns(), warnings));
            }
            String keyPath = label != null ? path : path + (path.isEmpty() ? "" : FormCells.PATH_SEPARATOR) + "행" + (index + 1);
            String key = String.join(FormCells.KEY_SEPARATOR, name, Objects.toString(section, ""), keyPath);
            Map<String, String> dimensions = new LinkedHashMap<>();
            if (section != null) {
                dimensions.put(SECTION, section);
            }
            dimensions.put(PATH, keyPath);
            rows.add(new NormalizedRows.Row(name, index + 1, null,
                    FormCells.uniqueKey(name, key, index + 1, seenKeys, warnings), label, NormalizedRows.DETAIL,
                    dimensions, cells));
        }
        return rows;
    }

    /** 가장 왼쪽 라벨이 그 줄의 계층 깊이다. 같은 깊이 이하의 조상은 새 라벨로 바뀐다. 라벨이 없으면 null(조상 유지). */
    private static String label(Attachment2Layout.Sheet config, Row row, String[] ancestors) {
        for (int depth = 0; depth < ancestors.length; depth++) {
            String text = CellTexts.text(row, config.lineColumns().get(depth));
            if (text != null) {
                ancestors[depth] = text;
                Arrays.fill(ancestors, depth + 1, ancestors.length, null);
                return text;
            }
        }
        return null;
    }
}
