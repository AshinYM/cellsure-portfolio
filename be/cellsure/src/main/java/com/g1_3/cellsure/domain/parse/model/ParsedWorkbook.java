package com.g1_3.cellsure.domain.parse.model;

import java.time.YearMonth;
import java.util.List;

/** 파일 한 개의 해석 결과. boundary는 실제로 적용한 실적 마지막 월이며 모르면 null이다. */
public record ParsedWorkbook(YearMonth boundary, List<ParsedRow> rows, List<ParseWarning> warnings) {

    public ParsedWorkbook {
        rows = List.copyOf(rows);
        warnings = List.copyOf(warnings);
    }
}
