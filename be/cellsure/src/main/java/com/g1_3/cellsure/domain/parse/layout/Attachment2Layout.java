package com.g1_3.cellsure.domain.parse.layout;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

import tools.jackson.core.JacksonException;

/**
 * 첨부2(투자회사 Financial Target) 읽는 법(CELL-91·129, FR-E1-01). 한 시트의 법인 블록(연결·별도·자회사1·2)을 읽는다.
 * 블록마다 열 위치가 시트별로 달라(연결PL BL·BZ, 상세PL BK·BY) 열 번호 대신 연도·성격·월 머리글 행으로 기간을 찾는다.
 * 행 번호는 엑셀에 보이는 1부터, 열은 엑셀 열 문자다. 단위는 억원이라 unit_multiplier로 천원으로 바꾼다.
 */
public record Attachment2Layout(
        String templateKey,
        String sheet,
        int yearRow,
        int kindRow,
        int monthRow,
        int firstDataRow,
        String entityColumn,
        List<String> lineColumns,
        BigDecimal unitMultiplier) {

    public static final String TEMPLATE_KEY = "ATTACHMENT_2";

    public Attachment2Layout {
        Objects.requireNonNull(sheet, "sheet");
        Objects.requireNonNull(entityColumn, "entity_column");
        Objects.requireNonNull(unitMultiplier, "unit_multiplier");
        lineColumns = List.copyOf(lineColumns);
    }

    /** template_revisions.mapping_rules가 첨부2 설정이면 읽고, 다른 양식이면 빈 값이다. 형식이 틀리면 IllegalArgumentException. */
    public static Optional<Attachment2Layout> fromJsonIfAttachment2(String mappingRules) {
        try {
            if (!TEMPLATE_KEY.equals(TemplateLayout.JSON.readValue(mappingRules, Map.class).get("template_key"))) {
                return Optional.empty();
            }
            return Optional.of(TemplateLayout.JSON.readValue(mappingRules, Attachment2Layout.class));
        } catch (JacksonException | NullPointerException e) {
            throw new IllegalArgumentException("양식 설정을 읽지 못했습니다.", e);
        }
    }
}
