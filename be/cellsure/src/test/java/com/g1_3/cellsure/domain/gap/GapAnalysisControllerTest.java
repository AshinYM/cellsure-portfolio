package com.g1_3.cellsure.domain.gap;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.YearMonth;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.gap.controller.GapAnalysisController;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewPage;
import com.g1_3.cellsure.domain.gap.dto.GapOverviewResponse;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.service.GapAnalysisService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(GapAnalysisController.class)
class GapAnalysisControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    GapAnalysisService gapAnalysisService;

    @Test
    void 갭_모아_보기는_조건을_해석해_넘기고_다음_커서를_meta에_싣는다() throws Exception {
        GapAnalysisFilter filter = new GapAnalysisFilter(4L, 5L, "광고비", YearMonth.of(2026, 9),
                ComparisonKind.PLAN_VS_CURRENT);
        given(gapAnalysisService.gaps(eq(8L), eq(filter), eq(null), eq(null), eq(1))).willReturn(new GapOverviewPage(
                new GapOverviewResponse(List.of(), List.of(), List.of(), List.of()), "301"));

        mockMvc.perform(get("/api/v1/gap-analysis").header("X-User-Id", "8")
                        .param("collection_cycle_id", "4").param("organization_id", "5")
                        .param("account_key", "광고비").param("period_month", "2026-09")
                        .param("comparison_kind", "PLAN_VS_CURRENT").param("page_size", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.gaps").isArray())
                .andExpect(jsonPath("$.meta.next_cursor").value("301"));
    }

    @Test
    void 정해지지_않은_비교_기준은_409_DECISION_REQUIRED다() throws Exception {
        GapAnalysisFilter filter = new GapAnalysisFilter(4L, null, null, null, null);
        given(gapAnalysisService.gaps(8L, filter, "MOM", null, null))
                .willThrow(new BusinessException(ErrorCode.DECISION_REQUIRED));

        mockMvc.perform(get("/api/v1/gap-analysis").header("X-User-Id", "8")
                        .param("collection_cycle_id", "4").param("comparison_basis", "MOM"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("DECISION_REQUIRED"));
    }

    @Test
    void 잘못된_월이나_비교_종류는_400이다() throws Exception {
        mockMvc.perform(get("/api/v1/gap-analysis").header("X-User-Id", "8")
                        .param("collection_cycle_id", "4").param("period_month", "2026-13"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/gap-analysis/reasons").header("X-User-Id", "8")
                        .param("collection_cycle_id", "4").param("period_month", "09"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/gap-analysis").header("X-User-Id", "8")
                        .param("collection_cycle_id", "4").param("comparison_kind", "PLAN"))
                .andExpect(status().isBadRequest());
    }
}
