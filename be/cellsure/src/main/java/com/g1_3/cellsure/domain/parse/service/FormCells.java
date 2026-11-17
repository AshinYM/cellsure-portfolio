package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;

import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook.ReadSheet;

/** 첨부2·3 읽기 공용: 시트 찾기, 연도·월 머리글, 금액 칸, 합계 검사, 줄 키(CELL-91). */
final class FormCells {

    static final String KEY_SEPARATOR = "|";
    static final String PATH_SEPARATOR = ">";
    static final String TOTAL = "TOTAL";
    static final String YEAR = "YEAR";
    static final String RATIO = "RATIO";
    /** 연간·합계 칸과 월 합의 차이를 같다고 볼 한도. 수식 계산값의 부동소수 오차(28.700000000000003)만 흡수한다. */
    private static final BigDecimal SUM_TOLERANCE = new BigDecimal("0.000001");
    /** "2026년", "'27년", "27년" */
    private static final Pattern YEAR_LABEL = Pattern.compile("^'?(\\d{4}|\\d{2})년$");
    private static final Pattern MONTH_LABEL = Pattern.compile("^(\\d{1,2})월$");
    private static final int CENTURY = 2000;
    private static final String FORMULA_ERROR_PREFIX = "#";
    private static final int TWO_DIGITS = 100;

    private FormCells() {
    }

    /** 첨부2·3 읽기 결과. sheets는 파일에 있어 읽은 시트(ERD version_sheets)다. */
    record Read(List<ReadSheet> sheets, List<NormalizedRows.Row> rows) {

        Read {
            sheets = List.copyOf(sheets);
            rows = List.copyOf(rows);
        }
    }

    /**
     * 열 머리글을 차원 이름으로 쓴다. 같은 열이 시트마다 띄어쓰기가 달라("실행과제 코드"·"실행과제코드") 공백·줄바꿈을 모두 뺀다.
     */
    static String headerName(String text) {
        return text == null ? null : text.replaceAll("\\s+", "");
    }

    /** 시트 이름 앞뒤 공백은 무시한다(첨부3 '투자사업 총괄표 '는 끝에 공백이 있다). */
    static Optional<Sheet> sheet(Workbook workbook, String name) {
        for (Sheet sheet : workbook) {
            if (sheet.getSheetName().strip().equals(name.strip())) {
                return Optional.of(sheet);
            }
        }
        return Optional.empty();
    }

    static Optional<Integer> year(String label) {
        if (label == null) {
            return Optional.empty();
        }
        Matcher m = YEAR_LABEL.matcher(label.replaceAll("\\s", ""));
        if (!m.matches()) {
            return Optional.empty();
        }
        int year = Integer.parseInt(m.group(1));
        return Optional.of(year < TWO_DIGITS ? CENTURY + year : year);
    }

    static Optional<Integer> month(String label) {
        if (label == null) {
            return Optional.empty();
        }
        Matcher m = MONTH_LABEL.matcher(label.strip());
        if (!m.matches()) {
            return Optional.empty();
        }
        int month = Integer.parseInt(m.group(1));
        return month >= 1 && month <= 12 ? Optional.of(month) : Optional.empty();
    }

    /** 금액 칸 하나. 빈 칸이면 null(적재하지 않음). */
    static NormalizedRows.Cell amount(String sheet, Row row, int column, LocalDate start, LocalDate end,
            String periodKind, String valueType, BigDecimal multiplier, List<ParseWarning> warnings) {
        String raw = CellTexts.text(row.getCell(column));
        return raw == null ? null : NormalizedRows.cell(sheet, CellTexts.ref(row.getRowNum(), column), start, end,
                periodKind, valueType, NormalizedRows.AMOUNT, NormalizedRows.UNIT_CODE, raw, multiplier, warnings);
    }

    /**
     * 비율 칸 하나(영업이익률 등). 단위 환산하지 않는다. 비율은 양식 수식이 계산하는 파생 값이라, 분모가 빈 블록에서 나는
     * 수식 오류(#DIV/0!)는 입력 오류가 아니므로 빈 칸처럼 적재하지 않는다.
     */
    static NormalizedRows.Cell ratio(String sheet, Row row, int column, LocalDate start, LocalDate end,
            String valueType, List<ParseWarning> warnings) {
        String raw = CellTexts.text(row.getCell(column));
        return raw == null || raw.startsWith(FORMULA_ERROR_PREFIX) ? null : NormalizedRows.cell(sheet, CellTexts.ref(row.getRowNum(), column), start, end,
                NormalizedRows.MONTH, valueType, RATIO, null, raw, BigDecimal.ONE, warnings);
    }

    /**
     * 연간·합계 칸이 월 칸의 합과 같은지 본다. 원본 양식은 합계 수식이 빠진 줄이 있어(첨부2 연간, 첨부3 R23·R68)
     * 수식을 믿지 않고 다시 더한다. 합계 칸이 글자면 금액 칸 검사가 이미 경고했으므로 넘어간다.
     */
    static void checkSum(String sheet, Row row, int totalColumn, List<Integer> monthColumns,
            List<ParseWarning> warnings) {
        BigDecimal sum = BigDecimal.ZERO;
        for (int column : monthColumns) {
            BigDecimal value = NormalizedRows.number(Optional.ofNullable(CellTexts.text(row.getCell(column))).orElse("0"));
            if (value == null) {
                return;
            }
            sum = sum.add(value);
        }
        String totalText = CellTexts.text(row.getCell(totalColumn));
        String ref = CellTexts.ref(row.getRowNum(), totalColumn);
        if (totalText == null) {
            if (sum.signum() != 0) {
                warnings.add(new ParseWarning(ParseWarningCode.SUM_MISMATCH, sheet, ref,
                        "합계 칸이 비어 있습니다(월 합계 " + sum.stripTrailingZeros().toPlainString() + ")."));
            }
            return;
        }
        BigDecimal total = NormalizedRows.number(totalText);
        if (total != null && total.subtract(sum).abs().compareTo(SUM_TOLERANCE) > 0) {
            warnings.add(new ParseWarning(ParseWarningCode.SUM_MISMATCH, sheet, ref, "합계 " + totalText
                    + "이(가) 월 합계 " + sum.stripTrailingZeros().toPlainString() + "와 다릅니다."));
        }
    }

    /** 시트 안에서 겹치는 줄 키는 뒤 줄에 #행번호를 붙이고 경고한다. */
    static String uniqueKey(String sheet, String key, int sourceRow, Set<String> seen, List<ParseWarning> warnings) {
        if (seen.add(key)) {
            return key;
        }
        warnings.add(new ParseWarning(ParseWarningCode.DUPLICATE_ROW_KEY, sheet, "A" + sourceRow,
                "같은 줄 키가 위에 있습니다: " + key));
        return key + "#" + sourceRow;
    }
}
