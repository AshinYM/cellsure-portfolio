package com.g1_3.cellsure.domain.parse.model;

import java.time.YearMonth;
import java.util.List;

/**
 * 파일 한 개의 해석 결과. boundary는 실제로 적용한 실적 마지막 월이며 모르면 null이다.
 * headerBoundary는 답안지 머리글에서 읽은 실적 마지막 월이다(지정 월과 무관, 못 읽으면 null). 월별 회차 대조에 쓴다.
 * fileYear는 블록 머리글로 정한 파일의 원장 연도다(같은 해에 계획·실적 블록이 함께 있는 해, 정하지 못하면 null). 원장 연도 대조에 쓴다.
 * sheets는 파일에 있어서 읽은 데이터 시트(ERD version_sheets)다.
 */
public record ParsedWorkbook(YearMonth boundary, YearMonth headerBoundary, Integer fileYear, List<ReadSheet> sheets,
        List<ParsedRow> rows, List<ParseWarning> warnings) {

    public ParsedWorkbook {
        sheets = List.copyOf(sheets);
        rows = List.copyOf(rows);
        warnings = List.copyOf(warnings);
    }

    /** order는 파일 안 시트 위치(0부터)다. display는 화면 격자용 시트 모양이다. */
    public record ReadSheet(String name, int order, SheetDisplay display) {
    }
}
