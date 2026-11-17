package com.g1_3.cellsure.domain.parse.layout;

import java.math.BigDecimal;
import java.util.List;
import java.util.Objects;

/**
 * 첨부2(투자회사 Financial Target) 읽는 법(CELL-91·129, FR-E1-01). 시트마다 연도·성격·월 머리글 행으로 기간 칸을 찾는다.
 * 블록마다 열 위치가 시트별로 달라(연결PL BL·BZ, 상세PL BK·BY) 열 번호를 적지 않는다. 연도·성격은 블록 첫 칸에만 있어도 된다.
 * 행 번호는 엑셀에 보이는 1부터, 열은 엑셀 열 문자다. 단위는 억원이라 unit_multiplier로 천원으로 바꾼다.
 */
public record Attachment2Layout(String templateKey, BigDecimal unitMultiplier, List<Sheet> sheets) {

    public static final String TEMPLATE_KEY = "ATTACHMENT_2";

    public Attachment2Layout {
        Objects.requireNonNull(unitMultiplier, "unit_multiplier");
        sheets = List.copyOf(sheets);
    }

    /**
     * section_column 칸의 글자가 구역(연결PL의 연결·별도·자회사, 상세PL의 ■ 내부거래 계획)이다. section_prefix가 있으면
     * 그 글자로 시작할 때만 구역이고, 아니면 계정 라벨이다. line_columns는 왼쪽부터 계정 계층 깊이다.
     * ratio_labels 줄은 금액이 아니라 비율이라 단위를 바꾸지 않고 합계 검사도 하지 않는다.
     */
    public record Sheet(
            String sheet,
            int yearRow,
            int kindRow,
            int monthRow,
            int firstDataRow,
            String sectionColumn,
            String sectionPrefix,
            String defaultSection,
            List<String> lineColumns,
            List<String> ratioLabels) {

        public Sheet {
            Objects.requireNonNull(sheet, "sheet");
            Objects.requireNonNull(sectionColumn, "section_column");
            lineColumns = List.copyOf(lineColumns);
            ratioLabels = ratioLabels == null ? List.of() : List.copyOf(ratioLabels);
        }
    }

    public static Attachment2Layout fromJson(String mappingRules) {
        return TemplateLayout.read(mappingRules, Attachment2Layout.class);
    }
}
