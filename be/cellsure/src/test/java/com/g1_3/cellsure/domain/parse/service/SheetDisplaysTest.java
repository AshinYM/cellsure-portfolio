package com.g1_3.cellsure.domain.parse.service;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.util.List;
import java.util.Map;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellRangeAddress;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.parse.model.SheetDisplay;
import com.g1_3.cellsure.domain.parse.model.SheetDisplay.Header;

class SheetDisplaysTest {

    @Test
    void 값이_있는_열_범위와_병합된_머리글과_본문_글자를_읽는다() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook()) {
            Sheet sheet = workbook.createSheet("OpEx");
            sheet.createRow(0).createCell(1).setCellValue("제목은 화면에 두지 않는다");
            Row block = sheet.createRow(1);
            block.createCell(1).setCellValue("팀코드");
            block.createCell(3).setCellValue("'26년 실적");
            sheet.addMergedRegion(new CellRangeAddress(1, 1, 3, 4));
            Row month = sheet.createRow(2);
            month.createCell(3).setCellValue("1월");
            month.createCell(4).setCellValue("2월");
            Row data = sheet.createRow(3);
            data.createCell(1).setCellValue("T01");
            data.createCell(2).setCellFormula("\"인건비\"");
            data.createCell(3).setCellValue(1500);
            workbook.getCreationHelper().createFormulaEvaluator().evaluateAll();

            SheetDisplay display = SheetDisplays.read(sheet, 2, 4);

            assertThat(display.columns()).containsExactly("B", "C", "D", "E");
            assertThat(display.headerRows()).containsExactly(
                    List.of(new Header("팀코드", 1), new Header("", 1), new Header("'26년 실적", 2)),
                    List.of(new Header("", 1), new Header("", 1), new Header("1월", 1), new Header("2월", 1)));
            assertThat(display.labels()).containsEntry("B4", "T01").containsEntry("C4", "인건비")
                    .containsEntry("D4", "1500").doesNotContainKey("B1").doesNotContainKey("B2");
            assertThat(display.autoFilled()).containsExactly("C4");
        }
    }

    @Test
    void 머리글이_따로_없는_시트는_모든_행을_본문으로_둔다() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook()) {
            Sheet sheet = workbook.createSheet("총괄표");
            sheet.createRow(0).createCell(0).setCellValue("▣ 투자사업");
            sheet.createRow(5).createCell(2).setCellValue(3);

            SheetDisplay display = SheetDisplays.read(sheet, 1, 1);

            assertThat(display.columns()).containsExactly("A", "B", "C");
            assertThat(display.headerRows()).isEmpty();
            assertThat(display.labels()).containsOnlyKeys("A1", "C6");
        }
    }

    @Test
    void 열_너비는_지정한_열은_그_너비를_기본_열은_기본_너비를_화면_픽셀로_준다() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook()) {
            Sheet sheet = workbook.createSheet("OpEx");
            Row row = sheet.createRow(0);
            row.createCell(0).setCellValue("계정");
            row.createCell(1).setCellValue(100);
            sheet.setColumnWidth(0, 20 * 256);

            SheetDisplay display = SheetDisplays.read(sheet, 1, 1);

            assertThat(display.columnWidths()).containsExactlyInAnyOrderEntriesOf(Map.of("A", 140, "B", 56));
        }
    }

    @Test
    void 숨긴_열의_너비는_0이다() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook()) {
            Sheet sheet = workbook.createSheet("OpEx");
            Row row = sheet.createRow(0);
            row.createCell(0).setCellValue("계정");
            row.createCell(1).setCellValue("숨김");
            sheet.setColumnHidden(1, true);

            SheetDisplay display = SheetDisplays.read(sheet, 1, 1);

            assertThat(display.columnWidths()).containsEntry("B", 0).containsEntry("A", 56);
        }
    }

    @Test
    void 빈_시트는_빈_모양이다() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook()) {
            assertThat(SheetDisplays.read(workbook.createSheet("빈"), 1, 2)).isEqualTo(SheetDisplay.EMPTY);
        }
    }
}
