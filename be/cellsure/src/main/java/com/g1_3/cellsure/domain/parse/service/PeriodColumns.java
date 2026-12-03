package com.g1_3.cellsure.domain.parse.service;

import java.time.YearMonth;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ValueType;

/**
 * 연도 블록 머리글 해석(FR-M1-06). 열 위치가 아니라 "'26년 실적" 같은 머리글의 연도·종류로 블록을 찾고,
 * 블록 안 월 머리글로 기간을 정한다. 블록 첫 칸(연간 칸)의 라벨은 틀리게 적힌 양식이 있어 읽지 않는다.
 */
final class PeriodColumns {

    private static final Pattern BLOCK = Pattern.compile("^'?(\\d{2}|\\d{4})년\\s*(계획|실적|추정)$");
    /** "2월2월"처럼 라벨이 겹쳐 저장된 칸이 있어 앞부분만 본다. */
    private static final Pattern MONTH = Pattern.compile("^(\\d{1,2})월");
    private static final int MONTHS_PER_YEAR = 12;
    private static final int CENTURY = 2000;

    /** 한 월 칸. blockKind는 머리글의 종류이며, 실적 블록은 경계 월로 실적·추정이 갈린다. */
    record PeriodColumn(int column, YearMonth month, ValueType blockKind) {
    }

    /** 연도 블록의 연간 칸과 그 블록의 월 칸. 연간 칸이 월 합계와 같은지 본다(E14, FN-UP-05). */
    record SumGroup(int totalColumn, List<Integer> monthColumns) {

        SumGroup {
            monthColumns = List.copyOf(monthColumns);
        }
    }

    private record BlockStart(int column, int year, ValueType kind) {
    }

    private PeriodColumns() {
    }

    static List<PeriodColumn> read(Sheet sheet, DataSheet layout, List<ParseWarning> warnings) {
        Row blockRow = sheet.getRow(layout.blockRow() - 1);
        Row monthRow = sheet.getRow(layout.monthRow() - 1);
        List<BlockStart> starts = blockStarts(blockRow);
        if (monthRow == null || starts.isEmpty()) {
            warnings.add(new ParseWarning(ParseWarningCode.HEADER_UNREADABLE, layout.sheet(), null,
                    "연도 블록 머리글을 찾지 못했습니다."));
            return List.of();
        }
        List<PeriodColumn> columns = new ArrayList<>();
        for (int i = 0; i < starts.size(); i++) {
            BlockStart start = starts.get(i);
            int end = i + 1 < starts.size() ? starts.get(i + 1).column() : monthRow.getLastCellNum();
            List<PeriodColumn> block = monthsOf(monthRow, start, end);
            if (block.size() != MONTHS_PER_YEAR || block.stream().map(PeriodColumn::month).distinct().count() != MONTHS_PER_YEAR) {
                warnings.add(new ParseWarning(ParseWarningCode.HEADER_UNREADABLE, layout.sheet(),
                        CellTexts.ref(layout.blockRow() - 1, start.column()), "블록의 월 머리글이 1월~12월이 아닙니다."));
                continue;
            }
            columns.addAll(block);
        }
        return List.copyOf(columns);
    }

    /** 월 머리글을 1~12월로 읽은 블록마다 연간 칸(블록 첫 칸)과 월 칸. 머리글 경고는 read가 남긴다. */
    static List<SumGroup> sumGroups(Sheet sheet, DataSheet layout) {
        Row blockRow = sheet.getRow(layout.blockRow() - 1);
        Row monthRow = sheet.getRow(layout.monthRow() - 1);
        List<BlockStart> starts = blockStarts(blockRow);
        if (monthRow == null) {
            return List.of();
        }
        List<SumGroup> groups = new ArrayList<>();
        for (int i = 0; i < starts.size(); i++) {
            BlockStart start = starts.get(i);
            int end = i + 1 < starts.size() ? starts.get(i + 1).column() : monthRow.getLastCellNum();
            List<PeriodColumn> block = monthsOf(monthRow, start, end);
            if (block.size() == MONTHS_PER_YEAR) {
                groups.add(new SumGroup(start.column(), block.stream().map(PeriodColumn::column).toList()));
            }
        }
        return List.copyOf(groups);
    }

    /**
     * 파일의 원장 연도. 첨부1은 전년 실적·올해 계획·올해 실적(추정)·내년 계획·내년 추정 블록을 함께 담으므로
     * 같은 해에 계획과 실적 블록이 함께 있는 해가 그 파일의 원장 연도다('26년 계획 + '26년 실적 → 2026).
     * 그런 해가 없으면(시험용 축소 파일) 가장 늦은 실적 블록의 해를 쓴다. 그런 해가 둘 이상이거나 실적 블록이 없으면 빈 값이다.
     */
    static Optional<Integer> fileYear(List<PeriodColumn> columns) {
        Set<Integer> planYears = new TreeSet<>();
        TreeSet<Integer> actualYears = new TreeSet<>();
        for (PeriodColumn column : columns) {
            if (column.blockKind() == ValueType.PLAN) {
                planYears.add(column.month().getYear());
            } else if (column.blockKind() == ValueType.ACTUAL) {
                actualYears.add(column.month().getYear());
            }
        }
        List<Integer> both = actualYears.stream().filter(planYears::contains).toList();
        if (both.size() == 1) {
            return Optional.of(both.getFirst());
        }
        return both.isEmpty() && !actualYears.isEmpty() ? Optional.of(actualYears.last()) : Optional.empty();
    }

    /** 월 이름(1~12)을 읽는다. 월이 아니면 빈 값. 답안지 경계 해석도 같은 규칙을 쓴다. */
    static Optional<Integer> month(String label) {
        if (label == null) {
            return Optional.empty();
        }
        Matcher matcher = MONTH.matcher(label);
        if (!matcher.find()) {
            return Optional.empty();
        }
        int month = Integer.parseInt(matcher.group(1));
        return month >= 1 && month <= MONTHS_PER_YEAR ? Optional.of(month) : Optional.empty();
    }

    private static List<BlockStart> blockStarts(Row blockRow) {
        if (blockRow == null) {
            return List.of();
        }
        List<BlockStart> starts = new ArrayList<>();
        for (Cell cell : blockRow) {
            String label = CellTexts.text(cell);
            Matcher matcher = label == null ? null : BLOCK.matcher(label);
            if (matcher != null && matcher.matches()) {
                int year = Integer.parseInt(matcher.group(1));
                starts.add(new BlockStart(cell.getColumnIndex(), year < CENTURY ? CENTURY + year : year,
                        kindOf(matcher.group(2))));
            }
        }
        return starts;
    }

    /** 블록 첫 칸(연간 칸) 다음부터 다음 블록 전까지의 월 칸. */
    private static List<PeriodColumn> monthsOf(Row monthRow, BlockStart start, int endExclusive) {
        List<PeriodColumn> months = new ArrayList<>();
        for (int column = start.column() + 1; column < endExclusive; column++) {
            int col = column;
            month(CellTexts.text(monthRow.getCell(column))).ifPresent(month ->
                    months.add(new PeriodColumn(col, YearMonth.of(start.year(), month), start.kind())));
        }
        return months;
    }

    private static ValueType kindOf(String label) {
        for (ValueType type : ValueType.values()) {
            if (type.label().equals(label)) {
                return type;
            }
        }
        throw new IllegalStateException("BLOCK 정규식과 ValueType 라벨이 맞지 않습니다: " + label);
    }
}
