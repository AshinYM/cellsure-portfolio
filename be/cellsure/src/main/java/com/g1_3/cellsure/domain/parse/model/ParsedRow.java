package com.g1_3.cellsure.domain.parse.model;

import java.util.List;

/** 한 줄(ERD data_rows)의 조직·계정과 그 줄의 월 칸들. sourceRow는 엑셀 행 번호(1부터)다. */
public record ParsedRow(String sheet, int sourceRow, RowOrganization organization, RowAccount account,
        List<ParsedCell> cells) {

    public ParsedRow {
        cells = List.copyOf(cells);
    }
}
