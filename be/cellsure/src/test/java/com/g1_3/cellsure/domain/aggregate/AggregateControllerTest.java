package com.g1_3.cellsure.domain.aggregate;

import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.aggregate.controller.AggregateController;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.OrganizationValueResponse;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService;
import com.g1_3.cellsure.domain.aggregate.service.ConsolidatedService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;

/** API-AG-01 전사 집계(CELL-93). */
@ApiControllerTest(AggregateController.class)
class AggregateControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    AggregateService aggregateService;

    @MockitoBean
    ConsolidatedService consolidatedService;

    @Test
    void 승인분_합계를_명세_필드_이름과_Decimal_문자열로_돌려준다() throws Exception {
        given(aggregateService.aggregate(8L, 3L, "OPEX|B100", YearMonth.of(2026, 5))).willReturn(new AggregateResponse(
                List.of(), List.of(new AggregateValueResponse("2026-05", "OPEX|B100", "ESTIMATE",
                        new BigDecimal("200.5"), null, new BigDecimal("200.5"))), null,
                List.of(new OrganizationValueResponse(11L, "2026-05", "OPEX|B100", "ESTIMATE",
                        new BigDecimal("200.5")))));

        mockMvc.perform(get("/api/v1/aggregates").param("collection_cycle_id", "3").param("account_key", "OPEX|B100")
                        .param("period_month", "2026-05").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.used_versions").isArray())
                .andExpect(jsonPath("$.data.values[0].period_month").value("2026-05"))
                .andExpect(jsonPath("$.data.values[0].account_key").value("OPEX|B100"))
                .andExpect(jsonPath("$.data.values[0].value_type").value("ESTIMATE"))
                .andExpect(jsonPath("$.data.values[0].approved_amount").value("200.5"))
                .andExpect(jsonPath("$.data.values[0].adjustment_amount").isEmpty())
                .andExpect(jsonPath("$.data.values[0].total_amount").value("200.5"))
                .andExpect(jsonPath("$.data.adjustment_set").isEmpty())
                .andExpect(jsonPath("$.data.organization_values[0].ledger_id").value("11"))
                .andExpect(jsonPath("$.data.organization_values[0].period_month").value("2026-05"))
                .andExpect(jsonPath("$.data.organization_values[0].account_key").value("OPEX|B100"))
                .andExpect(jsonPath("$.data.organization_values[0].value_type").value("ESTIMATE"))
                .andExpect(jsonPath("$.data.organization_values[0].approved_amount").value("200.5"));
    }

    @Test
    void 월_형식이_틀리면_INVALID_REQUEST이고_조회하지_않는다() throws Exception {
        mockMvc.perform(get("/api/v1/aggregates").param("collection_cycle_id", "3").param("period_month", "2026-5")
                        .header("X-User-Id", "8"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        verifyNoInteractions(aggregateService);
    }
}
