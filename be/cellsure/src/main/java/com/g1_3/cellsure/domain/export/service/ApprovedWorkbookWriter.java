package com.g1_3.cellsure.domain.export.service;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.util.Arrays;
import java.util.List;

import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.FillPatternType;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFCell;
import org.apache.poi.xssf.usermodel.XSSFCellStyle;
import org.apache.poi.xssf.usermodel.XSSFColor;
import org.apache.poi.xssf.usermodel.XSSFRow;
import org.apache.poi.xssf.usermodel.XSSFSheet;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원래 양식 사본의 입력 칸에만 승인 숫자를 쓴다(CELL-95, FR-M4-05). DB 없이 동작한다.
 * 채우기 없음·흰색의 값 칸에만 쓰고 수식과 서식은 보존한다. 합계 수식은 파일을 열 때 다시 계산되게 한다.
 */
public final class ApprovedWorkbookWriter {

    private static final Logger log = LoggerFactory.getLogger(ApprovedWorkbookWriter.class);
    private static final byte[] WHITE_RGB = {(byte) 255, (byte) 255, (byte) 255};

    public record ApprovedCell(String sheet, String cell, BigDecimal value) {
    }

    private ApprovedWorkbookWriter() {
    }

    public static byte[] write(byte[] original, List<ApprovedCell> cells) {
        try (XSSFWorkbook workbook = open(original); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            for (ApprovedCell approved : cells) {
                XSSFSheet sheet = workbook.getSheet(approved.sheet());
                if (sheet == null) {
                    continue;
                }
                XSSFCell cell = cellAt(sheet, new CellReference(approved.cell()));
                if (cell.getCellType() != CellType.FORMULA && isWhiteInput(workbook, cell.getCellStyle())) {
                    cell.setCellValue(approved.value().doubleValue());
                }
            }
            workbook.setForceFormulaRecalculation(true);
            workbook.write(out);
            return out.toByteArray();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static boolean isWhiteInput(XSSFWorkbook workbook, XSSFCellStyle style) {
        FillPatternType pattern = style.getFillPattern();
        if (pattern == FillPatternType.NO_FILL) {
            // POI는 패턴이 없는 그라데이션도 NO_FILL로 반환한다.
            var format = style.getCoreXf();
            return (format.isSetApplyFill() && !format.getApplyFill())
                    || !workbook.getStylesSource().getFillAt(Math.toIntExact(format.getFillId()))
                            .getCTFill().isSetGradientFill();
        }
        if (pattern != FillPatternType.SOLID_FOREGROUND) {
            return false;
        }
        XSSFColor color = style.getFillForegroundXSSFColor();
        // POI의 getRGBWithTint()는 팔레트 인덱스 색상을 해석하지 않는다.
        return color != null && color.getTint() >= 0 && Arrays.equals(color.getRGB(), WHITE_RGB);
    }

    /** 사용자에게는 처리 실패만 알리고, 왜 못 열었는지(예외 종류·스택)는 서버 로그에 남긴다. */
    private static XSSFWorkbook open(byte[] original) {
        try {
            return new XSSFWorkbook(new ByteArrayInputStream(original));
        } catch (IOException | RuntimeException e) {
            log.error("보관된 원본을 열 수 없음: bytes={}", original.length, e);
            throw new BusinessException(ErrorCode.PROCESSING_FAILED, "보관된 원본을 열 수 없습니다.");
        }
    }

    private static XSSFCell cellAt(XSSFSheet sheet, CellReference reference) {
        XSSFRow row = sheet.getRow(reference.getRow()) != null ? sheet.getRow(reference.getRow())
                : sheet.createRow(reference.getRow());
        return row.getCell(reference.getCol()) != null ? row.getCell(reference.getCol())
                : row.createCell(reference.getCol());
    }
}
