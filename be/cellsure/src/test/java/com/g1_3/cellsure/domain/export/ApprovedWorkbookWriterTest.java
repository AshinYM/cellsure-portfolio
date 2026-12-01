package com.g1_3.cellsure.domain.export;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.math.BigDecimal;
import java.util.List;

import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.FillPatternType;
import org.apache.poi.ss.usermodel.IndexedColors;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.extensions.XSSFCellFill;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.openxmlformats.schemas.spreadsheetml.x2006.main.CTFill;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter;
import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter.ApprovedCell;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/** CELL-95: 원래 양식 사본의 입력 칸에만 승인 숫자를 쓰고 수식·레이아웃은 그대로 둔다(FR-M4-05). */
class ApprovedWorkbookWriterTest {

    /** 보관된 원본이 xlsx가 아니면 업무 오류로 알리되, 원인(예외 종류)은 서버 로그에 남긴다. */
    @Test
    @ExtendWith(OutputCaptureExtension.class)
    void 보관된_원본을_열_수_없으면_처리_실패로_알리고_원인은_로그에_남긴다(CapturedOutput output) {
        assertThatThrownBy(() -> ApprovedWorkbookWriter.write(new byte[] {1, 2, 3}, List.of()))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.PROCESSING_FAILED));
        assertThat(output).contains("보관된 원본을 열 수 없음").contains("Exception");
    }

    @Test
    void 흰색_입력_칸에만_승인_숫자를_쓰고_색이_채워진_칸은_보존한다() throws Exception {
        byte[] original = workbook();
        byte[] written = ApprovedWorkbookWriter.write(original, List.of(
                new ApprovedCell("OpEx", "T6", BigDecimal.TEN),
                new ApprovedCell("OpEx", "U6", BigDecimal.TEN),
                new ApprovedCell("OpEx", "V6", BigDecimal.TEN)));

        try (XSSFWorkbook result = new XSSFWorkbook(new ByteArrayInputStream(written))) {
            Sheet sheet = result.getSheet("OpEx");
            assertThat(cell(sheet, "T6").getNumericCellValue()).isEqualTo(10);
            assertThat(cell(sheet, "U6").getNumericCellValue()).isEqualTo(200);
            assertThat(cell(sheet, "U6").getCellStyle().getFillForegroundColor())
                    .isEqualTo(IndexedColors.LIGHT_YELLOW.getIndex());
            assertThat(cell(sheet, "V6").getNumericCellValue()).isEqualTo(300);
        }
    }

    @Test
    void 입력_칸에_승인_숫자를_쓰고_수식_칸과_다른_칸은_그대로_둔다() throws Exception {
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

    private static byte[] workbook() throws Exception {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            Sheet sheet = workbook.createSheet("OpEx");
            var row = sheet.createRow(5);
            row.createCell(CellReference.convertColStringToIndex("O")).setCellValue("산출근거");
            row.createCell(CellReference.convertColStringToIndex("Q")).setCellFormula("SUM(R6:AC6)");
            row.createCell(CellReference.convertColStringToIndex("R")).setCellValue(100);
            var white = workbook.createCellStyle();
            white.setFillForegroundColor(IndexedColors.WHITE.getIndex());
            white.setFillPattern(FillPatternType.SOLID_FOREGROUND);
            row.createCell(CellReference.convertColStringToIndex("T")).setCellStyle(white);
            var yellow = workbook.createCellStyle();
            yellow.setFillForegroundColor(IndexedColors.LIGHT_YELLOW.getIndex());
            yellow.setFillPattern(FillPatternType.SOLID_FOREGROUND);
            var colored = row.createCell(CellReference.convertColStringToIndex("U"));
            colored.setCellStyle(yellow);
            colored.setCellValue(200);
            var gradient = new XSSFCellFill(CTFill.Factory.parse("""
                    <xml-fragment xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                      <x:gradientFill>
                        <x:stop position="0"><x:color rgb="FFFFFF99"/></x:stop>
                        <x:stop position="1"><x:color rgb="FFFFFFFF"/></x:stop>
                      </x:gradientFill>
                    </xml-fragment>
                    """), workbook.getStylesSource().getIndexedColors());
            var gradientStyle = workbook.createCellStyle();
            gradientStyle.getCoreXf().setFillId(workbook.getStylesSource().putFill(gradient));
            gradientStyle.getCoreXf().setApplyFill(true);
            var shaded = row.createCell(CellReference.convertColStringToIndex("V"));
            shaded.setCellStyle(gradientStyle);
            shaded.setCellValue(300);
            workbook.write(out);
            return out.toByteArray();
        }
    }
}
