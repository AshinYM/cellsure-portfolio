package com.g1_3.cellsure.domain.parse.service;

import java.time.YearMonth;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.BoundarySheet;
import com.g1_3.cellsure.domain.parse.model.ValueType;

/** 답안지 머리글에서 실적·추정 경계 월(실적이 적힌 마지막 월)을 읽는다(FR-M1-07). */
final class BoundaryReader {

    private static final Pattern YEAR = Pattern.compile("^(\\d{4})년$");

    private BoundaryReader() {
    }

    static Optional<YearMonth> read(Workbook workbook, BoundarySheet layout) {
        Sheet sheet = layout == null ? null : workbook.getSheet(layout.sheet());
        if (sheet == null) {
            return Optional.empty();
        }
        Row years = sheet.getRow(layout.yearRow() - 1);
        Row kinds = sheet.getRow(layout.kindRow() - 1);
        Row months = sheet.getRow(layout.monthRow() - 1);
        if (years == null || kinds == null || months == null) {
            return Optional.empty();
        }
        YearMonth last = null;
        for (Cell monthCell : months) {
            int column = monthCell.getColumnIndex();
            Optional<Integer> year = year(CellTexts.text(years.getCell(column)));
            Optional<Integer> month = PeriodColumns.month(CellTexts.text(monthCell));
            boolean actual = ValueType.ACTUAL.label().equals(CellTexts.text(kinds.getCell(column)));
            if (actual && year.isPresent() && month.isPresent()) {
                YearMonth candidate = YearMonth.of(year.get(), month.get());
                last = last == null || candidate.isAfter(last) ? candidate : last;
            }
        }
        return Optional.ofNullable(last);
    }

    private static Optional<Integer> year(String label) {
        Matcher matcher = label == null ? null : YEAR.matcher(label);
        return matcher != null && matcher.matches() ? Optional.of(Integer.parseInt(matcher.group(1))) : Optional.empty();
    }
}
