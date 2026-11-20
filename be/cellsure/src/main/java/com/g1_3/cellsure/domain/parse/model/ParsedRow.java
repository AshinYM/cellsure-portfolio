package com.g1_3.cellsure.domain.parse.model;

import java.util.List;

/**
 * 한 줄(ERD data_rows)의 조직·계정과 그 줄의 월 칸들. sourceRow는 엑셀 행 번호(1부터)다.
 * keyTexts는 양식 설정의 extra_key_columns 칸 원문이다(빈 칸은 ""). 줄 키 뒤에 이 순서로 붙는다(GD-9).
 */
public record ParsedRow(String sheet, int sourceRow, RowOrganization organization, RowAccount account,
        List<ParsedCell> cells, List<String> keyTexts) {

    public ParsedRow {
        cells = List.copyOf(cells);
        keyTexts = List.copyOf(keyTexts);
    }

    public ParsedRow(String sheet, int sourceRow, RowOrganization organization, RowAccount account,
            List<ParsedCell> cells) {
        this(sheet, sourceRow, organization, account, cells, List.of());
    }
}
