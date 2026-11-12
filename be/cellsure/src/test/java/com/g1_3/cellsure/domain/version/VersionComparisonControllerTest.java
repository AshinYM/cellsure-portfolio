package com.g1_3.cellsure.domain.version;

import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.version.controller.VersionComparisonController;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.DifferenceResponse;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.domain.version.service.VersionComparisonService;
import com.g1_3.cellsure.global.config.JacksonConfig;

@WebMvcTest(controllers = VersionComparisonController.class)
@Import(JacksonConfig.class)
class VersionComparisonControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    VersionComparisonService versionComparisonService;

    @Test
    void 차이_목록은_셀_양쪽과_문자열_delta_날짜_기간을_돌려준다() throws Exception {
        LocalDate apr = LocalDate.of(2026, 4, 1);
        CellResponse left = new CellResponse(1L, 11L, 5L, "E3", apr, LocalDate.of(2026, 4, 30), "MONTH", "ESTIMATE",
                "AMOUNT", "KRW_1000", new BigDecimal("100"), "100", BigDecimal.ONE, "RECOGNIZED");
        given(versionComparisonService.compare(1L, 2L, null, "2026-04", null, 1))
                .willReturn(new Page<>(List.of(
                        new DifferenceResponse(left, null, null)), "1"));

        mockMvc.perform(get("/api/v1/version-comparisons")
                        .param("left_document_version_id", "1")
                        .param("right_document_version_id", "2")
                        .param("period_month", "2026-04")
                        .param("page_size", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].left_cell.cell_value_id").value("1"))
                .andExpect(jsonPath("$.data[0].left_cell.cell_value_period_start").value("2026-04-01"))
                .andExpect(jsonPath("$.data[0].left_cell.cell_value_normalized_value").value("100"))
                .andExpect(jsonPath("$.data[0].right_cell").isEmpty())
                .andExpect(jsonPath("$.data[0].delta").isEmpty())
                .andExpect(jsonPath("$.meta.next_cursor").value("1"));
    }

    @Test
    void 두_버전은_필수다() throws Exception {
        mockMvc.perform(get("/api/v1/version-comparisons").param("left_document_version_id", "1"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }
}
