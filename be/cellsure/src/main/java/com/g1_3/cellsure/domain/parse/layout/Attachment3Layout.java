package com.g1_3.cellsure.domain.parse.layout;

import java.math.BigDecimal;
import java.util.List;
import java.util.Objects;

/**
 * 첨부3(CapEx 경영계획) 읽는 법(CELL-91, FR-E1-04). 블록 수·행 위치가 파일마다 달라(고정자산 사업 2~5블록) 행 번호 대신
 * 블록 제목(▣)·합계 라벨·사업명으로 경계를 찾는다. 열 의미도 블록마다 달라(CapEx AH='28년, 지분투자 AH='26년) 블록 머리글에서 읽는다.
 * 열은 엑셀 열 문자, 행은 엑셀에 보이는 1부터다. 단위는 억원이라 unit_multiplier로 천원으로 바꾼다.
 */
public record Attachment3Layout(String templateKey, BigDecimal unitMultiplier, List<ProjectSheet> projectSheets,
        List<AssetSheet> assetSheets) {

    public static final String TEMPLATE_KEY = "ATTACHMENT_3";

    public Attachment3Layout {
        Objects.requireNonNull(unitMultiplier, "unit_multiplier");
        projectSheets = List.copyOf(projectSheets);
        assetSheets = List.copyOf(assetSheets);
    }

    /**
     * 사업 한 줄이 한 행인 표(투자사업·이월사업 총괄표). title_prefix로 시작하는 title_column 칸이 블록 제목이고, 그 아래
     * header_rows개 행이 머리글이다. title_column이 total_label인 행이 블록 합계다. amount_columns는 기간 없는 금액 열이고,
     * 나머지 머리글 열은 월(N월)·연도(NN년)·합계(연간)가 아니면 코드·이름 차원이다.
     */
    public record ProjectSheet(String sheet, String titleColumn, String titlePrefix, int headerRows, String labelColumn,
            String totalLabel, List<String> amountColumns) {

        public ProjectSheet {
            Objects.requireNonNull(sheet, "sheet");
            Objects.requireNonNull(titleColumn, "title_column");
            Objects.requireNonNull(titlePrefix, "title_prefix");
            amountColumns = List.copyOf(amountColumns);
        }
    }

    /**
     * 사업마다 자산유형 × 월 블록이 이어지는 표(고정자산 취득계획). project_column 글자가 새 사업 블록의 시작이고,
     * class_column이 total_label인 행이 블록 합계, project_column이 summary_label인 블록이 전체 합계다.
     */
    public record AssetSheet(String sheet, int yearRow, int monthRow, String divisionColumn, String projectColumn,
            String classColumn, String labelColumn, String totalLabel, String summaryLabel) {

        public AssetSheet {
            Objects.requireNonNull(sheet, "sheet");
        }
    }

    public static Attachment3Layout fromJson(String mappingRules) {
        return TemplateLayout.read(mappingRules, Attachment3Layout.class);
    }
}
