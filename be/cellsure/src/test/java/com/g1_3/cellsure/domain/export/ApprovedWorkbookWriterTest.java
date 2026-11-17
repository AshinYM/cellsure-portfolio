package com.g1_3.cellsure.domain.export;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.util.List;

import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter;
import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter.ApprovedCell;

/** CELL-95: 원래 양식 사본의 입력 칸에만 승인 숫자를 쓰고 수식·레이아웃은 그대로 둔다(FR-M4-05). */
class ApprovedWorkbookWriterTest {

    @Test
    void 입력_칸에_승인_숫자를_쓰고_수식_칸과_다른_칸은_그대로_둔다() throws IOException {
        byte[] original = workbook();

        byte[] written = ApprovedWorkbookWriter.write(original, List.of(
                new ApprovedCell("OpEx", "R6", new BigDecimal("150")),
                new ApprovedCell("OpEx", "S7", new BigDecimal("-5.5")),
                // 수식 칸·없는 시트에는 쓰지 않는다
                new ApprovedCell("OpEx", "Q6", new BigDecimal("999")),
                new ApprovedCell("없는 시트", "A1", BigDecimal.ONE)));

        try (XSSFWorkbook result = new XSSFWorkbook(new ByteArrayInputStream(written))) {
            Sheet sheet = result.getSheet("OpEx");
            assertThat(cell(sheet, "R6").getNumericCellValue()).isEqualTo(150);
            assertThat(cell(sheet, "S7").getNumericCellValue()).isEqualTo(-5.5);
            assertThat(cell(sheet, "Q6").getCellType()).isEqualTo(CellType.FORMULA);
            assertThat(cell(sheet, "Q6").getCellFormula()).isEqualTo("SUM(R6:AC6)");
            assertThat(cell(sheet, "O6").getStringCellValue()).isEqualTo("산출근거");
            assertThat(result.getSheet("없는 시트")).isNull();
            assertThat(result.getForceFormulaRecalculation()).isTrue();
        }
    }

    private static org.apache.poi.ss.usermodel.Cell cell(Sheet sheet, String ref) {
        CellReference r = new CellReference(ref);
        return sheet.getRow(r.getRow()).getCell(r.getCol());
    }

    private static byte[] workbook() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            Sheet sheet = workbook.createSheet("OpEx");
            var row = sheet.createRow(5);
            row.createCell(CellReference.convertColStringToIndex("O")).setCellValue("산출근거");
            row.createCell(CellReference.convertColStringToIndex("Q")).setCellFormula("SUM(R6:AC6)");
            row.createCell(CellReference.convertColStringToIndex("R")).setCellValue(100);
            workbook.write(out);
            return out.toByteArray();
        }
    }
}
