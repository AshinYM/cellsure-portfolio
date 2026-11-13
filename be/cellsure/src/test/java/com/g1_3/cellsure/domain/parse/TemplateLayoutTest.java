package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.RowKey;

class TemplateLayoutTest {

    @Test
    void 첨부1_양식_설정을_읽는다() {
        TemplateLayout layout = TemplateLayout.fromClasspath("template-layouts/attachment1.json");

        assertThat(layout.templateKey()).isEqualTo("ATTACHMENT_1");
        assertThat(layout.codeSheets().organization().teamCodeColumn()).isEqualTo("E");
        assertThat(layout.dataSheets()).extracting(DataSheet::rowKey)
                .containsExactly(RowKey.TEAM_BUDGET_CODE, RowKey.ORGANIZATION_ACCOUNT_LABEL);
    }

    @Test
    void 줄_구분에_필요한_열이_빠진_설정은_거부한다() {
        assertThatThrownBy(() -> new DataSheet("시트", 4, 5, 6, RowKey.TEAM_BUDGET_CODE, "F", null, null, null))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 없는_설정_파일은_거부한다() {
        assertThatThrownBy(() -> TemplateLayout.fromClasspath("template-layouts/none.json"))
                .isInstanceOf(IllegalStateException.class);
    }
}
