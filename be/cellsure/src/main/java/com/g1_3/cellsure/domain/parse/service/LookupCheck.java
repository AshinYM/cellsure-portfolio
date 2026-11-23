package com.g1_3.cellsure.domain.parse.service;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

import org.apache.poi.ss.usermodel.FormulaError;
import org.apache.poi.ss.usermodel.Row;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.Lookup;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;

/**
 * OpEx 입력 코드로 조회한 수식 칸의 #N/A 검사(11/18 PM 합의, 오류정의서 E9 종결).
 * 코드마다 사용 행 전체가 #N/A이면 양식의 기본 동작이라 통과하고, 일부 줄만 #N/A이면 그 줄의 코드 칸을 누락·오입력으로 경고한다.
 * 같은 칸에 이미 코드 경고(코드표에 없음·오타·계층 불일치)가 있으면 한 원인을 두 번 세지 않도록 빼고 센다.
 */
final class LookupCheck {

    private static final String NOT_AVAILABLE = FormulaError.NA.getString();
    private static final Set<ParseWarningCode> CODE_WARNINGS = Set.of(ParseWarningCode.CODE_NOT_FOUND,
            ParseWarningCode.CODE_TYPO, ParseWarningCode.CODE_LEVEL_MISMATCH);

    /**
     * 읽은 줄 하나.
     * @param blank 월 금액이 하나도 없는 줄
     * @param used 줄 키가 적혀 인식률 후보가 되는 사용 행(D-08). 사용 행만 #N/A를 센다.
     */
    record ReadRow(Row row, boolean blank, boolean used) {
    }

    private LookupCheck() {
    }

    static List<ParseWarning> partialNotAvailable(DataSheet layout, List<ReadRow> rows, List<ParseWarning> warnings) {
        Set<String> codeWarningCells = warnings.stream()
                .filter(w -> layout.sheet().equals(w.sheet()) && CODE_WARNINGS.contains(w.code()))
                .map(ParseWarning::cell)
                .collect(Collectors.toSet());
        List<ReadRow> used = rows.stream().filter(ReadRow::used).toList();
        List<ParseWarning> found = new ArrayList<>();
        for (Lookup lookup : layout.lookups()) {
            found.addAll(check(layout.sheet(), lookup, used, codeWarningCells));
        }
        return found;
    }

    private static List<ParseWarning> check(String sheet, Lookup lookup, List<ReadRow> used, Set<String> codeWarningCells) {
        List<ReadRow> notAvailable = used.stream().filter(r -> notAvailable(r.row(), lookup)).toList();
        if (notAvailable.isEmpty() || notAvailable.size() == used.size()) {
            return List.of();
        }
        return notAvailable.stream()
                .map(r -> new ReadRowCell(r, CellTexts.ref(r.row().getRowNum(), lookup.codeColumn())))
                .filter(c -> !codeWarningCells.contains(c.cell()))
                .map(c -> warning(sheet, lookup, c))
                .toList();
    }

    private record ReadRowCell(ReadRow row, String cell) {
    }

    private static ParseWarning warning(String sheet, Lookup lookup, ReadRowCell target) {
        ParseWarning warning = new ParseWarning(ParseWarningCode.LOOKUP_PARTIAL_NA, sheet, target.cell(),
                lookup.codeColumn() + "열 코드로 조회한 값이 #N/A입니다. 일부 줄만 #N/A라 코드 누락·오입력으로 봅니다.");
        return target.row().blank() ? warning.onBlankRow() : warning;
    }

    private static boolean notAvailable(Row row, Lookup lookup) {
        return lookup.resultColumns().stream().anyMatch(column -> NOT_AVAILABLE.equals(CellTexts.text(row, column)));
    }
}
