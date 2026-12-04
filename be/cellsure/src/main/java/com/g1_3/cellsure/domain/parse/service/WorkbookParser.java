package com.g1_3.cellsure.domain.parse.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Path;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.SortedSet;
import java.util.function.Supplier;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.ss.usermodel.WorkbookFactory;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedRow;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;
import com.g1_3.cellsure.domain.parse.model.RowAccount;
import com.g1_3.cellsure.domain.parse.model.RowOrganization;
import com.g1_3.cellsure.domain.parse.model.ValueType;
import com.g1_3.cellsure.domain.parse.service.PeriodColumns.PeriodColumn;
import com.g1_3.cellsure.domain.parse.service.PeriodColumns.SumGroup;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 양식 설정대로 엑셀을 읽어 줄마다 조직·계정, 칸마다 기간·값 유형을 붙인다(CELL-64, FR-M1-01·05·06·07).
 * LLM 없이 설정(규칙)만으로 읽는다. 해석하지 못한 부분은 멈추지 않고 경고로 남긴다(업로드는 막지 않음).
 * DB 적재·단위 정규화는 CELL-65가 한다.
 */
@Component
public class WorkbookParser {

    private static final Logger log = LoggerFactory.getLogger(WorkbookParser.class);
    private static final RowOrganization NO_ORGANIZATION = new RowOrganization(null, null, null, null, null, null);

    /**
     * @param submittedThroughMonth 제출할 때 지정한 실적 마지막 월(1~12, document_versions.actual_through_month). 없으면 null.
     *                              연도는 파일에서 실적 블록이 있는 가장 늦은 연도로 본다(11/13 결정).
     *                              답안지에서 읽은 값과 다르면 지정값을 쓰고 경고한다(D-18).
     */
    public ParsedWorkbook parse(TemplateLayout layout, InputStream file, Integer submittedThroughMonth) {
        return parse(layout, () -> open(file), submittedThroughMonth);
    }

    ParsedWorkbook parse(TemplateLayout layout, Supplier<Workbook> source, Integer submittedThroughMonth) {
        try (Workbook workbook = source.get()) {
            return parse(layout, workbook, submittedThroughMonth);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    /** 파일에 있는 데이터 시트와 그 기간 칸. */
    private record SheetToRead(DataSheet layout, Sheet sheet, List<PeriodColumn> periods, List<SumGroup> sumGroups) {
    }

    private static ParsedWorkbook parse(TemplateLayout layout, Workbook workbook, Integer submittedThroughMonth) {
        List<ParseWarning> warnings = new ArrayList<>();
        List<SheetToRead> sheets = sheetsToRead(layout, workbook, warnings);
        YearMonth submitted = submittedBoundary(sheets, submittedThroughMonth);
        Optional<YearMonth> header = BoundaryReader.read(workbook, layout.boundarySheet());
        YearMonth boundary = resolveBoundary(layout, header, submitted, warnings);
        CodeBook codes = CodeBook.read(workbook, layout.codeSheets(), warnings);
        List<ParsedRow> rows = new ArrayList<>();
        for (SheetToRead sheet : sheets) {
            rows.addAll(readRows(sheet, codes, boundary, warnings));
        }
        List<ParsedWorkbook.ReadSheet> readSheets = sheets.stream()
                .map(s -> new ParsedWorkbook.ReadSheet(s.layout().sheet(), workbook.getSheetIndex(s.sheet()),
                        SheetDisplays.read(s.sheet(), headerFirstRow(s.layout()), s.layout().firstDataRow())))
                .toList();
        SortedSet<Integer> ledgerYears = PeriodColumns.ledgerYears(
                sheets.stream().flatMap(s -> s.periods().stream()).toList());
        return new ParsedWorkbook(boundary, header.orElse(null), ledgerYears, readSheets, rows, warnings);
    }

    /** 블록·월·열 이름 행 가운데 가장 위가 머리글의 시작이다. */
    private static int headerFirstRow(DataSheet layout) {
        int first = Math.min(layout.blockRow(), layout.monthRow());
        return layout.labelRow() == null ? first : Math.min(first, layout.labelRow());
    }

    private static List<SheetToRead> sheetsToRead(TemplateLayout layout, Workbook workbook, List<ParseWarning> warnings) {
        List<SheetToRead> sheets = new ArrayList<>();
        for (DataSheet dataSheet : layout.dataSheets()) {
            Sheet sheet = workbook.getSheet(dataSheet.sheet());
            if (sheet == null) {
                warnings.add(new ParseWarning(ParseWarningCode.SHEET_MISSING, dataSheet.sheet(), null, "시트가 없습니다."));
                continue;
            }
            sheets.add(new SheetToRead(dataSheet, sheet, PeriodColumns.read(sheet, dataSheet, warnings),
                    PeriodColumns.sumGroups(sheet, dataSheet)));
            warnOutsideInputCells(sheet, dataSheet, warnings);
        }
        return sheets;
    }

    /** 데이터 줄 전체(월 값이 없는 줄 포함)에서 열 이름이 없는 열의 값을 찾는다(E24). 읽지는 않는다. */
    private static void warnOutsideInputCells(Sheet sheet, DataSheet layout, List<ParseWarning> warnings) {
        if (layout.labelRow() == null) {
            return;
        }
        Row labels = sheet.getRow(layout.labelRow() - 1);
        for (Row row : sheet) {
            if (!layout.inRange(row.getRowNum() + 1)) {
                continue;
            }
            for (Cell cell : row) {
                boolean labeled = labels != null && CellTexts.text(labels.getCell(cell.getColumnIndex())) != null;
                if (!labeled && CellTexts.text(cell) != null) {
                    warnings.add(new ParseWarning(ParseWarningCode.OUTSIDE_INPUT_CELL, layout.sheet(),
                            CellTexts.ref(row.getRowNum(), cell.getColumnIndex()), "입력 칸이 아닌 곳(이름 없는 열)에 값이 있습니다."));
                }
            }
        }
    }

    /** 지정 월에 파일의 마지막 실적 연도를 붙인다. 지정 월이나 실적 블록이 없으면 null. */
    private static YearMonth submittedBoundary(List<SheetToRead> sheets, Integer submittedThroughMonth) {
        if (submittedThroughMonth == null) {
            return null;
        }
        return sheets.stream()
                .flatMap(s -> s.periods().stream())
                .filter(p -> p.blockKind() == ValueType.ACTUAL)
                .map(p -> p.month().getYear())
                .max(Integer::compare)
                .map(year -> YearMonth.of(year, submittedThroughMonth))
                .orElse(null);
    }

    static Workbook open(InputStream file) {
        try {
            return new XSSFWorkbook(file);
        } catch (IOException | RuntimeException e) {
            log.warn("xlsx로 열 수 없는 파일: {}: {}", e.getClass().getSimpleName(), e.getMessage());
            throw unreadable();
        }
    }

    static Workbook open(Path file) {
        try {
            return WorkbookFactory.create(file.toFile(), null, true);
        } catch (IOException | RuntimeException e) {
            // 파일 기반 POI 예외의 메시지에는 경로가 포함될 수 있다.
            log.warn("xlsx로 열 수 없는 파일: {}", e.getClass().getSimpleName());
            throw unreadable();
        }
    }

    private static BusinessException unreadable() {
        return new BusinessException(ErrorCode.UNREADABLE_FILE,
                ErrorCode.UNREADABLE_FILE.defaultMessage() + " 파일이 손상되었습니다.");
    }

    private static YearMonth resolveBoundary(TemplateLayout layout, Optional<YearMonth> read, YearMonth submitted,
            List<ParseWarning> warnings) {
        String sheet = layout.boundarySheet() == null ? null : layout.boundarySheet().sheet();
        if (submitted != null) {
            read.filter(value -> !value.equals(submitted)).ifPresent(value -> warnings.add(new ParseWarning(
                    ParseWarningCode.BOUNDARY_MISMATCH, sheet, null, "머리글 " + value + ", 지정 " + submitted)));
            return submitted;
        }
        if (read.isEmpty()) {
            warnings.add(new ParseWarning(ParseWarningCode.BOUNDARY_UNKNOWN, sheet, null, "실적·추정 경계 월을 알 수 없습니다."));
        }
        return read.orElse(null);
    }

    private static List<ParsedRow> readRows(SheetToRead toRead, CodeBook codes, YearMonth boundary,
            List<ParseWarning> warnings) {
        DataSheet layout = toRead.layout();
        List<PeriodColumn> periods = toRead.periods();
        List<ParsedRow> rows = new ArrayList<>();
        List<LookupCheck.ReadRow> readRows = new ArrayList<>();
        for (Row row : toRead.sheet()) {
            // E5: 답안지가 합산하지 않는 줄(OpEx 376행부터)은 읽지도 오류로 보지도 않는다.
            if (!layout.inRange(row.getRowNum() + 1)) {
                continue;
            }
            List<ParsedCell> cells = periods.stream()
                    .map(p -> new ParsedCell(CellTexts.ref(row.getRowNum(), p.column()), p.month(),
                            valueTypeOf(p, boundary), CellTexts.text(row.getCell(p.column())), isCandidate(p)))
                    .toList();
            // 양식에 미리 적힌 빈 줄은 건너뛴다. 값이 하나라도 있거나 줄 키가 적힌 줄은 빈 칸까지 모두 남긴다(D-08).
            boolean blank = cells.stream().allMatch(c -> c.rawValue() == null);
            if (cells.isEmpty() || blank && !hasRowKey(row, layout)) {
                continue;
            }
            // 값이 없는 미정리 빈 줄의 코드 경고도 보여 준다. 다만 빈 줄 표시를 달아 파일을 막지는 않는다(AI/Data 11/23).
            List<ParseWarning> rowWarnings = new ArrayList<>();
            ParsedRow parsed = keyedRow(row, layout, codes, cells, rowWarnings);
            checkAnnualSums(toRead, row, rowWarnings);
            checkScaleOutliers(layout.sheet(), periods, cells, rowWarnings);
            rowWarnings.forEach(w -> warnings.add(blank ? w.onBlankRow() : w));
            rows.add(parsed);
            readRows.add(new LookupCheck.ReadRow(row, blank, hasRowKey(row, layout)));
        }
        warnings.addAll(LookupCheck.partialNotAvailable(layout, readRows, warnings));
        return rows;
    }

    /**
     * E14(FN-UP-05): 연간 칸 숫자가 그 블록 1~12월 합과 다르면 SUM_MISMATCH 확인 필요(비차단). 첨부1의 연간 칸은 원래 합계
     * 수식이라, 비어 있으면 검사하지 않는다(첨부2·3은 수식이 빠진 줄이 있어 빈 합계 칸도 경고한다).
     */
    private static void checkAnnualSums(SheetToRead toRead, Row row, List<ParseWarning> warnings) {
        for (SumGroup group : toRead.sumGroups()) {
            if (CellTexts.text(row.getCell(group.totalColumn())) != null) {
                FormCells.checkSum(toRead.layout().sheet(), row, group.totalColumn(), group.monthColumns(), warnings);
            }
        }
    }

    /**
     * 내용상 이상치(CELL-226): 한 줄의 월 금액을 연도 블록(머리글의 연도·종류)마다 묶어 판정한다. 실적 블록은 경계 월 뒤가
     * 추정이어도 한 블록이다(AI/Data 기준의 '26AE). 승인본 칸(계획·전년 실적)도 매월 검사한다(12/02 PM).
     */
    private static void checkScaleOutliers(String sheet, List<PeriodColumn> periods, List<ParsedCell> cells,
            List<ParseWarning> warnings) {
        Map<String, Map<String, String>> blocks = new LinkedHashMap<>();
        for (int i = 0; i < periods.size(); i++) {
            PeriodColumn period = periods.get(i);
            blocks.computeIfAbsent(period.month().getYear() + "-" + period.blockKind(), k -> new LinkedHashMap<>())
                    .put(cells.get(i).cell(), cells.get(i).rawValue());
        }
        for (Map<String, String> block : blocks.values()) {
            for (ScaleOutlierCheck.Hit<String> hit : ScaleOutlierCheck.detect(block, sheet)) {
                warnings.add(new ParseWarning(ParseWarningCode.SCALE_OUTLIER, sheet, hit.key(),
                        hit.message()));
            }
        }
    }

    /** D-08: 머리글이 "추정"인 블록(OpEx '27년 추정)은 쓰지 않는 칸이라 읽어 두되 인식률 후보에서 뺀다. */
    private static boolean isCandidate(PeriodColumn column) {
        return column.blockKind() != ValueType.ESTIMATE;
    }

    /** D-08: 값이 비어도 후보로 볼 줄. OpEx는 예산코드, 매출은 조직명·관리분류가 모두 적힌 줄이다. */
    private static boolean hasRowKey(Row row, DataSheet layout) {
        return switch (layout.rowKey()) {
            case TEAM_BUDGET_CODE -> CellTexts.text(row, layout.budgetCodeColumn()) != null;
            case ORGANIZATION_ACCOUNT_LABEL -> CellTexts.text(row, layout.organizationNameColumn()) != null
                    && CellTexts.text(row, layout.accountColumn()) != null;
        };
    }

    /** 실적 블록에서 경계 월 뒤의 달은 추정이다. 경계를 모르면 머리글 종류 그대로 둔다. */
    private static ValueType valueTypeOf(PeriodColumn column, YearMonth boundary) {
        boolean estimated = column.blockKind() == ValueType.ACTUAL && boundary != null && column.month().isAfter(boundary);
        return estimated ? ValueType.ESTIMATE : column.blockKind();
    }

    private static ParsedRow keyedRow(Row row, DataSheet layout, CodeBook codes, List<ParsedCell> cells,
            List<ParseWarning> warnings) {
        return switch (layout.rowKey()) {
            case TEAM_BUDGET_CODE -> teamBudgetRow(row, layout, codes, cells, warnings);
            case ORGANIZATION_ACCOUNT_LABEL -> organizationAccountRow(row, layout, codes, cells, warnings);
        };
    }

    /** TEAM_BUDGET_CODE 시트: 팀코드·예산코드로 조직과 계정을 찾는다. 코드표에 없으면 원인 경고를 남기고 원문 코드만 둔다. */
    private static ParsedRow teamBudgetRow(Row row, DataSheet layout, CodeBook codes, List<ParsedCell> cells,
            List<ParseWarning> warnings) {
        int rowIndex = row.getRowNum();
        String teamCode = CellTexts.text(row, layout.teamCodeColumn());
        String budgetCode = CellTexts.text(row, layout.budgetCodeColumn());
        RowOrganization organization = teamCode == null ? NO_ORGANIZATION : codes.team(teamCode).orElseGet(() -> {
            warnings.add(unknownCode(layout, rowIndex, layout.teamCodeColumn(), "팀코드", teamCode,
                    codes.upperLevel(teamCode).orElse(null), codes.similarTeamCode(teamCode).orElse(null)));
            return new RowOrganization(null, null, null, null, teamCode, null);
        });
        String account = budgetCode == null ? null : codes.account(budgetCode).orElseGet(() -> {
            warnings.add(unknownCode(layout, rowIndex, layout.budgetCodeColumn(), "예산코드", budgetCode,
                    null, codes.similarBudgetCode(budgetCode).orElse(null)));
            return null;
        });
        return new ParsedRow(layout.sheet(), rowIndex + 1, organization, new RowAccount(budgetCode, account), cells,
                keyTexts(row, layout));
    }

    /** ORGANIZATION_ACCOUNT_LABEL 시트: 조직명·계정명 글자로 줄을 식별한다. 조직명이 코드표에 없으면 경고만 남긴다. */
    private static ParsedRow organizationAccountRow(Row row, DataSheet layout, CodeBook codes, List<ParsedCell> cells,
            List<ParseWarning> warnings) {
        int rowIndex = row.getRowNum();
        String divisionName = CellTexts.text(row, layout.organizationNameColumn());
        String divisionCode = divisionName == null ? null : codes.divisionCode(divisionName).orElseGet(() -> {
            warnings.add(codeNotFound(layout, rowIndex, layout.organizationNameColumn(), "조직명"));
            return null;
        });
        RowOrganization organization = new RowOrganization(divisionCode, divisionName, null, null, null, null);
        RowAccount account = new RowAccount(null, CellTexts.text(row, layout.accountColumn()));
        return new ParsedRow(layout.sheet(), rowIndex + 1, organization, account, cells, keyTexts(row, layout));
    }

    private static List<String> keyTexts(Row row, DataSheet layout) {
        return layout.extraKeyColumns().stream().map(column -> Objects.toString(CellTexts.text(row, column), ""))
                .toList();
    }

    /**
     * 한 칸에 하나의 원인만 남긴다: 다른 계층 코드 → 오타 → 코드표에 없음 순서.
     * @param upperLevel 값이 상위 조직 코드이면 그 계층 이름, 아니면 null
     * @param similar 공백·전각·대소문자만 다른 코드표의 코드, 없으면 null
     */
    private static ParseWarning unknownCode(DataSheet layout, int rowIndex, String column, String what, String value,
            String upperLevel, String similar) {
        String cell = CellTexts.ref(rowIndex, column);
        if (upperLevel != null) {
            return new ParseWarning(ParseWarningCode.CODE_LEVEL_MISMATCH, layout.sheet(), cell,
                    what + " 칸에 " + upperLevel + "가 있습니다: " + value);
        }
        if (similar != null) {
            return new ParseWarning(ParseWarningCode.CODE_TYPO, layout.sheet(), cell,
                    "오타로 보입니다. 코드표의 " + similar + "과 공백·전각·대소문자만 다릅니다: " + value);
        }
        return codeNotFound(layout, rowIndex, column, what);
    }

    private static ParseWarning codeNotFound(DataSheet layout, int rowIndex, String column, String what) {
        return new ParseWarning(ParseWarningCode.CODE_NOT_FOUND, layout.sheet(), CellTexts.ref(rowIndex, column),
                "코드표에 없는 " + what + "입니다.");
    }
}
