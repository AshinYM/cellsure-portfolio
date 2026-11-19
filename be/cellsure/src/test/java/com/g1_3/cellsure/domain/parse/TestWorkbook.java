package com.g1_3.cellsure.domain.parse;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.time.YearMonth;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;

/**
 * 첨부1 설정(template-layouts/attachment1.json)과 같은 위치에 칸을 채운 작은 가짜 엑셀.
 * 현업 코드 대신 가짜 코드(D1, T01, B100 등)만 쓴다.
 */
public final class TestWorkbook {

    public static final String OPEX = "OpEx_세부_IFRS15後";
    public static final String SALES = "매출_세부_IFRS15後";
    public static final String ANSWER = "답안지_IFRS15後";
    public static final String ORGANIZATION_CODES = "조직코드";
    public static final String BUDGET_CODES = "예산코드";

    private final XSSFWorkbook workbook = new XSSFWorkbook();

    /** 코드표 두 개만 있는 빈 첨부1. */
    public static TestWorkbook withCodeSheets() {
        return new TestWorkbook()
                .set(ORGANIZATION_CODES, "A3", "D1").set(ORGANIZATION_CODES, "B3", "사업부가")
                .set(ORGANIZATION_CODES, "C3", "H1").set(ORGANIZATION_CODES, "D3", "본부가")
                .set(ORGANIZATION_CODES, "E3", "T01").set(ORGANIZATION_CODES, "F3", "팀가")
                .set(ORGANIZATION_CODES, "A4", "D2").set(ORGANIZATION_CODES, "B4", "사업부나")
                .set(ORGANIZATION_CODES, "C4", "H2").set(ORGANIZATION_CODES, "D4", "본부나")
                .set(ORGANIZATION_CODES, "E4", "T02").set(ORGANIZATION_CODES, "F4", "팀나")
                .set(BUDGET_CODES, "A3", "B100").set(BUDGET_CODES, "C3", "계정가")
                // 같은 예산코드가 GL코드마다 여러 줄 있다. 첫 줄을 쓴다.
                .set(BUDGET_CODES, "A4", "B100").set(BUDGET_CODES, "C4", "계정가-중복")
                .set(BUDGET_CODES, "A5", "B200").set(BUDGET_CODES, "C5", "계정나");
    }

    /** 답안지 머리글: 2026년 1월부터 boundary까지 실적, 이후 12월까지 추정. I열부터 쓴다. */
    public TestWorkbook answerBoundary(YearMonth boundary) {
        for (int month = 1; month <= 12; month++) {
            String column = CellReference.convertNumToColString(CellReference.convertColStringToIndex("I") + month);
            set(ANSWER, column + "5", "2026년");
            set(ANSWER, column + "6", month <= boundary.getMonthValue() ? "실적" : "추정");
            set(ANSWER, column + "8", month + "월");
        }
        return this;
    }

    /** firstColumn에 블록 머리글(연간 칸), 그 오른쪽 12칸에 1월~12월 머리글을 쓴다. */
    public TestWorkbook block(String sheet, int blockRow, int monthRow, String firstColumn, String blockLabel,
            String annualLabel) {
        set(sheet, firstColumn + blockRow, blockLabel);
        set(sheet, firstColumn + monthRow, annualLabel);
        int first = CellReference.convertColStringToIndex(firstColumn);
        for (int month = 1; month <= 12; month++) {
            // 실제 양식처럼 "2월2월" 같은 겹친 라벨도 섞는다.
            String label = month % 2 == 0 ? month + "월" + month + "월" : month + "월";
            set(sheet, CellReference.convertNumToColString(first + month) + monthRow, label);
        }
        return this;
    }

    public TestWorkbook set(String sheetName, String ref, Object value) {
        Cell cell = cell(sheetName, ref);
        if (value instanceof Number number) {
            cell.setCellValue(number.doubleValue());
        } else {
            cell.setCellValue((String) value);
        }
        return this;
    }

    TestWorkbook formula(String sheetName, String ref, String formula) {
        cell(sheetName, ref).setCellFormula(formula);
        return this;
    }

    /** 수식 칸의 저장된 계산값을 채운다(엑셀에서 열고 저장한 상태). */
    TestWorkbook evaluateFormulas() {
        workbook.getCreationHelper().createFormulaEvaluator().evaluateAll();
        return this;
    }

    public byte[] bytes() {
        try (workbook; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            workbook.write(out);
            return out.toByteArray();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private Cell cell(String sheetName, String ref) {
        Sheet sheet = workbook.getSheet(sheetName) != null ? workbook.getSheet(sheetName) : workbook.createSheet(sheetName);
        CellReference reference = new CellReference(ref);
        Row row = sheet.getRow(reference.getRow()) != null ? sheet.getRow(reference.getRow())
                : sheet.createRow(reference.getRow());
        return row.getCell(reference.getCol()) != null ? row.getCell(reference.getCol())
                : row.createCell(reference.getCol());
    }
}
