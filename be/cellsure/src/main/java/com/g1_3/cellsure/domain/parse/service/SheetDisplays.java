package com.g1_3.cellsure.domain.parse.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellRangeAddress;
import org.apache.poi.ss.util.CellReference;

import com.g1_3.cellsure.domain.parse.model.SheetDisplay;
import com.g1_3.cellsure.domain.parse.model.SheetDisplay.Header;

/** 열어 둔 시트에서 화면용 격자 모양(SheetDisplay)을 읽는다. 양식과 상관없이 칸의 글자와 병합만 본다. */
final class SheetDisplays {

    private SheetDisplays() {
    }

    /**
     * headerFirstRow부터 bodyFirstRow 앞까지가 머리글이고 bodyFirstRow부터 끝까지가 본문이다(엑셀에 보이는 1부터).
     * 머리글 위의 제목 줄은 화면에 두지 않는다. 머리글이 따로 없는 시트는 두 값을 같게 준다.
     */
    static SheetDisplay read(Sheet sheet, int headerFirstRow, int bodyFirstRow) {
        int headerFrom = headerFirstRow - 1;
        int bodyFrom = bodyFirstRow - 1;
        Map<String, String> labels = new LinkedHashMap<>();
        List<String> autoFilled = new ArrayList<>();
        int first = Integer.MAX_VALUE;
        int last = -1;
        for (Row row : sheet) {
            if (row.getRowNum() < headerFrom) {
                continue;
            }
            for (Cell cell : row) {
                String text = CellTexts.text(cell);
                if (text == null) {
                    continue;
                }
                first = Math.min(first, cell.getColumnIndex());
                last = Math.max(last, cell.getColumnIndex());
                if (row.getRowNum() >= bodyFrom) {
                    String ref = CellTexts.ref(row.getRowNum(), cell.getColumnIndex());
                    labels.put(ref, text);
                    if (cell.getCellType() == CellType.FORMULA && cell.getCachedFormulaResultType() == CellType.STRING) {
                        autoFilled.add(ref);
                    }
                }
            }
        }
        if (last < 0) {
            return SheetDisplay.EMPTY;
        }
        List<String> columns = IntStream.rangeClosed(first, last).mapToObj(CellReference::convertNumToColString).toList();
        List<CellRangeAddress> merged = sheet.getMergedRegions();
        List<List<Header>> headerRows = new ArrayList<>();
        for (int index = headerFrom; index < bodyFrom; index++) {
            headerRows.add(headerRow(sheet, merged, index, first, last));
        }
        return new SheetDisplay(columns, headerRows, labels, autoFilled, columnWidths(sheet, first, last));
    }

    /** 너비를 지정하지 않은 열은 POI가 시트 기본 너비를 준다. */
    private static Map<String, Integer> columnWidths(Sheet sheet, int first, int last) {
        Map<String, Integer> widths = new LinkedHashMap<>();
        for (int index = first; index <= last; index++) {
            int width = sheet.isColumnHidden(index) ? 0 : Math.round(sheet.getColumnWidthInPixels(index));
            widths.put(CellReference.convertNumToColString(index), width);
        }
        return widths;
    }

    /** 병합 칸은 첫 행에만 글자를 두고, 열 범위를 벗어난 부분은 잘라 span을 센다. */
    private static List<Header> headerRow(Sheet sheet, List<CellRangeAddress> merged, int rowIndex, int first,
            int last) {
        List<Header> headers = new ArrayList<>();
        int column = first;
        while (column <= last) {
            CellRangeAddress region = regionAt(merged, rowIndex, column);
            if (region == null) {
                headers.add(new Header(label(sheet, rowIndex, column), 1));
                column++;
                continue;
            }
            int end = Math.min(region.getLastColumn(), last);
            String label = rowIndex == region.getFirstRow() ? label(sheet, rowIndex, region.getFirstColumn()) : "";
            headers.add(new Header(label, end - column + 1));
            column = end + 1;
        }
        return headers;
    }

    private static CellRangeAddress regionAt(List<CellRangeAddress> merged, int rowIndex, int column) {
        for (CellRangeAddress region : merged) {
            if (region.isInRange(rowIndex, column)) {
                return region;
            }
        }
        return null;
    }

    private static String label(Sheet sheet, int rowIndex, int column) {
        Row row = sheet.getRow(rowIndex);
        String text = row == null ? null : CellTexts.text(row.getCell(column));
        return text == null ? "" : text;
    }
}
