package com.g1_3.cellsure.domain.export.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.util.List;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원래 양식 사본의 입력 칸에만 승인 숫자를 쓴다(CELL-95, FR-M4-05). DB 없이 동작한다.
 * 수식 칸은 쓰지 않고, 서식·레이아웃·다른 칸은 원본 그대로다. 합계 수식은 파일을 열 때 다시 계산되게 한다.
 */
public final class ApprovedWorkbookWriter {

    private static final Logger log = LoggerFactory.getLogger(ApprovedWorkbookWriter.class);

    public record ApprovedCell(String sheet, String cell, BigDecimal value) {
    }

    private ApprovedWorkbookWriter() {
    }

    public static byte[] write(byte[] original, List<ApprovedCell> cells) {
        try (XSSFWorkbook workbook = open(original); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            for (ApprovedCell approved : cells) {
                Sheet sheet = workbook.getSheet(approved.sheet());
                if (sheet == null) {
                    continue;
                }
                Cell cell = cellAt(sheet, new CellReference(approved.cell()));
                if (cell.getCellType() != CellType.FORMULA) {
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

    /** 사용자에게는 처리 실패만 알리고, 왜 못 열었는지(예외 종류·스택)는 서버 로그에 남긴다. */
    private static XSSFWorkbook open(byte[] original) {
        try {
            return new XSSFWorkbook(new ByteArrayInputStream(original));
        } catch (IOException | RuntimeException e) {
            log.error("보관된 원본을 열 수 없음: bytes={}", original.length, e);
            throw new BusinessException(ErrorCode.PROCESSING_FAILED, "보관된 원본을 열 수 없습니다.");
        }
    }

    private static Cell cellAt(Sheet sheet, CellReference reference) {
        Row row = sheet.getRow(reference.getRow()) != null ? sheet.getRow(reference.getRow())
                : sheet.createRow(reference.getRow());
        return row.getCell(reference.getCol()) != null ? row.getCell(reference.getCol())
                : row.createCell(reference.getCol());
    }
}
