package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.FormulaError;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.util.CellReference;

/** 엑셀 칸을 저장된 그대로의 문자열로 읽는다. 수식은 다시 계산하지 않고 저장된 계산값을 쓴다. */
final class CellTexts {

    private CellTexts() {
    }

    /** 빈 칸·공백뿐인 칸은 null. 숫자는 지수 표기 없이, 끝의 0을 떼고 돌려준다. */
    static String text(Cell cell) {
        if (cell == null) {
            return null;
        }
        CellType type = cell.getCellType() == CellType.FORMULA ? cell.getCachedFormulaResultType() : cell.getCellType();
        String value = switch (type) {
            case STRING -> cell.getStringCellValue();
            case NUMERIC -> BigDecimal.valueOf(cell.getNumericCellValue()).stripTrailingZeros().toPlainString();
            case BOOLEAN -> String.valueOf(cell.getBooleanCellValue());
            case ERROR -> FormulaError.forInt(cell.getErrorCellValue()).getString();
            default -> null;
        };
        return value == null || value.isBlank() ? null : value.strip();
    }

    static String text(Row row, String column) {
        return row == null ? null : text(row.getCell(CellReference.convertColStringToIndex(column)));
    }

    /** 0부터 센 행·열을 "R6" 같은 엑셀 주소로 바꾼다. */
    static String ref(int rowIndex, int columnIndex) {
        return new CellReference(rowIndex, columnIndex).formatAsString();
    }

    static String ref(int rowIndex, String column) {
        return ref(rowIndex, CellReference.convertColStringToIndex(column));
    }
}
