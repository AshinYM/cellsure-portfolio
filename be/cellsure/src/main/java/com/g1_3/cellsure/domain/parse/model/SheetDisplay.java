package com.g1_3.cellsure.domain.parse.model;

import java.util.List;
import java.util.Map;

/**
 * 화면이 원본처럼 격자를 그리는 시트 모양(API-UP-05 version_sheet_layout_snapshot의 화면용 키, FE domain/grid.ts SheetLayout).
 * columns는 값이 있는 열 범위, headerRows는 머리글 행(병합 칸은 span), labels는 머리글 아래 칸의 원본 글자(키는 셀 주소),
 * autoFilled는 수식이 글자를 채운 칸(코드표 조회 등 입력 칸이 아님)이다. 숫자 칸도 labels에 있지만 화면은 적재된 값을 먼저 쓴다.
 * columnWidths는 columns 각 열의 원본 엑셀 너비(화면 픽셀, 숨긴 열은 0)다.
 */
public record SheetDisplay(List<String> columns, List<List<Header>> headerRows, Map<String, String> labels,
        List<String> autoFilled, Map<String, Integer> columnWidths) {

    public static final SheetDisplay EMPTY = new SheetDisplay(List.of(), List.of(), Map.of(), List.of(), Map.of());

    public SheetDisplay {
        columns = List.copyOf(columns);
        headerRows = headerRows.stream().map(List::copyOf).toList();
        labels = Map.copyOf(labels);
        autoFilled = List.copyOf(autoFilled);
        columnWidths = Map.copyOf(columnWidths);
    }

    /** 머리글 한 칸. span은 가로로 합친 열 수다. */
    public record Header(String label, int span) {
    }
}
