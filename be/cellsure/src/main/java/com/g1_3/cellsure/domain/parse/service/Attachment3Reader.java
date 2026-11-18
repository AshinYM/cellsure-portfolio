package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.ss.util.CellReference;

import com.g1_3.cellsure.domain.parse.layout.Attachment3Layout;
import com.g1_3.cellsure.domain.parse.layout.Attachment3Layout.AssetSheet;
import com.g1_3.cellsure.domain.parse.layout.Attachment3Layout.ProjectSheet;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook.ReadSheet;
import com.g1_3.cellsure.domain.parse.model.ValueType;

/**
 * 첨부3을 사업 줄·자산유형 줄과 금액 칸으로 읽는다(CELL-91, FR-E1-04). 실행과제 코드·이월사업 Code·투자유형 같은 열은
 * 줄 차원(data_rows.data_row_dimensions)에 머리글 이름으로 담고, '27년 월별은 MONTH, '28·'29년 등 연도 열은 YEAR 계획이다.
 * 합계 행은 TOTAL 줄로 적재하고, 연간·합계 열은 적재하지 않고 월 합계와 맞는지만 본다(가이드 8절 함정 2·3).
 * 별첨 코드 시트는 코드표라 읽지 않는다(코드 대조는 승인 흐름이 없는 MVP 범위 밖).
 */
final class Attachment3Reader {

    static final String BLOCK = "block";
    static final String PROJECT = "project";
    static final String DIVISION = "division";
    static final String ASSET_CLASS = "asset_class";
    private static final String PLAN = ValueType.PLAN.name();
    private static final Set<String> TOTAL_HEADERS = Set.of("연간", "합계");

    private Attachment3Reader() {
    }

    private record Period(int index, LocalDate start, LocalDate end, String kind) {
    }

    private record SumGroup(int totalColumn, List<Integer> monthColumns) {
    }

    /** 블록 머리글에서 나눈 열 종류. dimensions·amounts는 열 번호 → 머리글 이름이다. */
    private record Columns(List<Period> periods, List<SumGroup> groups, Map<Integer, String> dimensions,
            Map<Integer, String> amounts) {
    }

    static FormCells.Read read(Attachment3Layout layout, Workbook workbook, List<ParseWarning> warnings) {
        List<ReadSheet> sheets = new ArrayList<>();
        List<NormalizedRows.Row> rows = new ArrayList<>();
        for (ProjectSheet config : layout.projectSheets()) {
            // 블록마다 머리글이 시트 중간에 있어 따로 떼지 않고 모든 행을 본문으로 둔다.
            find(workbook, config.sheet(), 1, 1, sheets, warnings)
                    .ifPresent(sheet -> rows.addAll(projectRows(layout.unitMultiplier(), config, sheet, warnings)));
        }
        for (AssetSheet config : layout.assetSheets()) {
            find(workbook, config.sheet(), Math.min(config.yearRow(), config.monthRow()),
                    Math.max(config.yearRow(), config.monthRow()) + 1, sheets, warnings)
                    .ifPresent(sheet -> rows.addAll(assetRows(layout.unitMultiplier(), config, sheet, warnings)));
        }
        return new FormCells.Read(sheets, rows);
    }

    /** headerFirstRow·bodyFirstRow는 화면 격자의 머리글·본문 시작 행이다(SheetDisplays). */
    private static Optional<Sheet> find(Workbook workbook, String name, int headerFirstRow, int bodyFirstRow,
            List<ReadSheet> sheets, List<ParseWarning> warnings) {
        Optional<Sheet> found = FormCells.sheet(workbook, name);
        found.ifPresentOrElse(sheet -> sheets.add(new ReadSheet(sheet.getSheetName(), workbook.getSheetIndex(sheet),
                        SheetDisplays.read(sheet, headerFirstRow, bodyFirstRow))),
                () -> warnings.add(new ParseWarning(ParseWarningCode.SHEET_MISSING, name, null, "시트가 없습니다: " + name)));
        return found;
    }

    // ---- 투자사업·이월사업 총괄표 ----

    private static List<NormalizedRows.Row> projectRows(BigDecimal multiplier, ProjectSheet config, Sheet sheet,
            List<ParseWarning> warnings) {
        String name = sheet.getSheetName();
        List<NormalizedRows.Row> rows = new ArrayList<>();
        Set<String> seenKeys = new HashSet<>();
        String block = null;
        Columns columns = null;
        for (int index = 0; index <= sheet.getLastRowNum(); index++) {
            Row row = sheet.getRow(index);
            String title = row == null ? null : CellTexts.text(row, config.titleColumn());
            if (title != null && title.startsWith(config.titlePrefix())) {
                columns = columns(sheet, index, config);
                // "▣ 작성 Guide"처럼 금액 머리글이 없는 블록은 표가 아니다.
                boolean table = !columns.periods().isEmpty() || !columns.amounts().isEmpty();
                block = table ? title.substring(config.titlePrefix().length()).strip() : null;
                index += table ? config.headerRows() : 0;
                continue;
            }
            if (row == null || block == null) {
                continue;
            }
            boolean total = config.totalLabel().equals(title);
            projectRow(multiplier, name, row, block, total, columns, config, seenKeys, warnings).ifPresent(rows::add);
            block = total ? null : block;
        }
        return rows;
    }

    private static Optional<NormalizedRows.Row> projectRow(BigDecimal multiplier, String name, Row row, String block,
            boolean total, Columns columns, ProjectSheet config, Set<String> seenKeys, List<ParseWarning> warnings) {
        Map<String, String> dimensions = new LinkedHashMap<>();
        dimensions.put(BLOCK, block);
        if (!total) {
            columns.dimensions().forEach((column, header) -> Optional.ofNullable(CellTexts.text(row.getCell(column)))
                    .ifPresent(value -> dimensions.put(header, value)));
        }
        List<NormalizedRows.Cell> cells = Stream.concat(
                columns.periods().stream().map(p -> FormCells.amount(name, row, p.index(), p.start(), p.end(),
                        p.kind(), PLAN, multiplier, warnings)),
                columns.amounts().keySet().stream().map(column -> FormCells.amount(name, row, column, null, null,
                        null, null, multiplier, warnings)))
                .filter(Objects::nonNull)
                .toList();
        if (dimensions.size() == 1 && cells.isEmpty()) {
            return Optional.empty();
        }
        columns.groups().forEach(g -> FormCells.checkSum(name, row, g.totalColumn(), g.monthColumns(), warnings));
        String label = total ? config.totalLabel() : CellTexts.text(row, config.labelColumn());
        String key = String.join(FormCells.KEY_SEPARATOR, name, block, label != null ? label : "행" + (row.getRowNum() + 1));
        return Optional.of(new NormalizedRows.Row(name, row.getRowNum() + 1, null,
                FormCells.uniqueKey(name, key, row.getRowNum() + 1, seenKeys, warnings), label,
                total ? FormCells.TOTAL : NormalizedRows.DETAIL, dimensions, cells));
    }

    /** 위 머리글 행의 연도("27년")는 오른쪽 월 열로 이어진다. 아래 머리글이 없는 연도 열("28년")은 그 해 전체다. */
    private static Columns columns(Sheet sheet, int titleIndex, ProjectSheet config) {
        Row main = sheet.getRow(titleIndex + 1);
        Row sub = config.headerRows() > 1 ? sheet.getRow(titleIndex + 2) : null;
        Set<Integer> amountColumns = new HashSet<>(config.amountColumns().stream()
                .map(CellReference::convertColStringToIndex).toList());
        List<Period> periods = new ArrayList<>();
        List<SumGroup> groups = new ArrayList<>();
        Map<Integer, String> dimensions = new LinkedHashMap<>();
        Map<Integer, String> amounts = new LinkedHashMap<>();
        Integer year = null;
        int last = Math.max(main == null ? 0 : main.getLastCellNum(), sub == null ? 0 : sub.getLastCellNum());
        for (int index = 0; index < last; index++) {
            String top = FormCells.headerName(main == null ? null : CellTexts.text(main.getCell(index)));
            String bottom = FormCells.headerName(sub == null ? null : CellTexts.text(sub.getCell(index)));
            year = top == null ? year : FormCells.year(top).orElse(null);
            Optional<Integer> month = FormCells.month(bottom);
            String header = bottom != null ? bottom : top;
            if (amountColumns.contains(index)) {
                if (header != null) {
                    amounts.put(index, header);
                }
            } else if (month.isPresent() && year != null) {
                YearMonth period = YearMonth.of(year, month.get());
                periods.add(new Period(index, period.atDay(1), period.atEndOfMonth(), NormalizedRows.MONTH));
                if (!groups.isEmpty()) {
                    groups.getLast().monthColumns().add(index);
                }
            } else if (isTotalHeader(bottom)) {
                groups.add(new SumGroup(index, new ArrayList<>()));
            } else if (bottom == null && top != null && FormCells.year(top).isPresent()) {
                int whole = FormCells.year(top).get();
                periods.add(new Period(index, LocalDate.of(whole, 1, 1), LocalDate.of(whole, 12, 31), FormCells.YEAR));
            } else if (header != null) {
                dimensions.put(index, header);
            }
        }
        return new Columns(periods, groups.stream().filter(g -> !g.monthColumns().isEmpty()).toList(), dimensions,
                amounts);
    }

    // ---- 고정자산 취득계획 ----

    private static List<NormalizedRows.Row> assetRows(BigDecimal multiplier, AssetSheet config, Sheet sheet,
            List<ParseWarning> warnings) {
        String name = sheet.getSheetName();
        Columns columns = assetColumns(sheet, config);
        if (columns.periods().isEmpty()) {
            warnings.add(new ParseWarning(ParseWarningCode.HEADER_UNREADABLE, name, null, "연도·월 머리글을 찾지 못했습니다."));
            return List.of();
        }
        List<NormalizedRows.Row> rows = new ArrayList<>();
        Set<String> seenKeys = new HashSet<>();
        String division = null;
        String project = null;
        String assetClass = null;
        for (int index = config.monthRow(); index <= sheet.getLastRowNum(); index++) {
            Row row = sheet.getRow(index);
            if (row == null) {
                continue;
            }
            String projectText = CellTexts.text(row, config.projectColumn());
            if (projectText != null) {
                project = projectText;
                division = CellTexts.text(row, config.divisionColumn());
                assetClass = null;
            }
            assetClass = Objects.requireNonNullElse(CellTexts.text(row, config.classColumn()), Objects.toString(assetClass, ""));
            if (project == null) {
                continue;
            }
            assetRow(multiplier, name, row, columns, config, division, project, assetClass, seenKeys, warnings)
                    .ifPresent(rows::add);
        }
        return rows;
    }

    private static Optional<NormalizedRows.Row> assetRow(BigDecimal multiplier, String name, Row row, Columns columns,
            AssetSheet config, String division, String project, String assetClass, Set<String> seenKeys,
            List<ParseWarning> warnings) {
        boolean blockTotal = config.totalLabel().equals(assetClass);
        String label = blockTotal ? config.totalLabel() : CellTexts.text(row, config.labelColumn());
        List<NormalizedRows.Cell> cells = columns.periods().stream()
                .map(p -> FormCells.amount(name, row, p.index(), p.start(), p.end(), p.kind(), PLAN, multiplier,
                        warnings))
                .filter(Objects::nonNull)
                .toList();
        // 자산유형 19줄 중 몇 줄에만 값이 있는 희소 행렬이라(가이드 4절) 값 없는 줄은 적재하지 않는다. 합계 칸 검사는 한다.
        columns.groups().forEach(g -> FormCells.checkSum(name, row, g.totalColumn(), g.monthColumns(), warnings));
        if (cells.isEmpty() && !blockTotal) {
            return Optional.empty();
        }
        Map<String, String> dimensions = new LinkedHashMap<>();
        if (division != null) {
            dimensions.put(DIVISION, division);
        }
        dimensions.put(PROJECT, project);
        dimensions.put(ASSET_CLASS, assetClass);
        boolean total = blockTotal || project.equals(config.summaryLabel());
        String key = String.join(FormCells.KEY_SEPARATOR, name, project, assetClass,
                label != null ? label : "행" + (row.getRowNum() + 1));
        return Optional.of(new NormalizedRows.Row(name, row.getRowNum() + 1, null,
                FormCells.uniqueKey(name, key, row.getRowNum() + 1, seenKeys, warnings), label,
                total ? FormCells.TOTAL : NormalizedRows.DETAIL, dimensions, cells));
    }

    private static Columns assetColumns(Sheet sheet, AssetSheet config) {
        Row years = sheet.getRow(config.yearRow() - 1);
        Row months = sheet.getRow(config.monthRow() - 1);
        List<Period> periods = new ArrayList<>();
        List<Integer> monthColumns = new ArrayList<>();
        List<SumGroup> groups = new ArrayList<>();
        Integer year = null;
        int last = months == null ? 0 : months.getLastCellNum();
        for (int index = 0; index < last; index++) {
            String yearText = years == null ? null : CellTexts.text(years.getCell(index));
            year = yearText == null ? year : FormCells.year(yearText).orElse(null);
            String monthText = CellTexts.text(months.getCell(index));
            Optional<Integer> month = FormCells.month(monthText);
            if (month.isPresent() && year != null) {
                YearMonth period = YearMonth.of(year, month.get());
                periods.add(new Period(index, period.atDay(1), period.atEndOfMonth(), NormalizedRows.MONTH));
                monthColumns.add(index);
            } else if (isTotalHeader(monthText)) {
                groups.add(new SumGroup(index, List.copyOf(monthColumns)));
            }
        }
        return new Columns(periods, groups, Map.of(), Map.of());
    }

    private static boolean isTotalHeader(String header) {
        return header != null && TOTAL_HEADERS.contains(header);
    }
}
