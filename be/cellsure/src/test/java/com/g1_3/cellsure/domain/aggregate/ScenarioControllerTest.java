package com.g1_3.cellsure.domain.aggregate;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.aggregate.controller.AdjustmentController;
import com.g1_3.cellsure.domain.aggregate.controller.ScenarioController;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentItemResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentRequest;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentSetResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioRequest;
import com.g1_3.cellsure.domain.aggregate.service.AdjustmentService;
import com.g1_3.cellsure.domain.aggregate.service.ScenarioService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;

/** API-AG-02·03·05 Contingency·시나리오(CELL-94). 명세 필드 이름으로 받고 201로 돌려준다. */
@ApiControllerTest({AdjustmentController.class, ScenarioController.class})
class ScenarioControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    AdjustmentService adjustmentService;

    @MockitoBean
    ScenarioService scenarioService;

    @Test
    void Contingency_개정을_명세_필드로_받아_201로_돌려준다() throws Exception {
        AdjustmentRequest request = new AdjustmentRequest(
                List.of(new AdjustmentRequest.Item("2026-05", "-1500.5", "환율")));
        given(adjustmentService.save(8L, 3L, request)).willReturn(new AdjustmentResponse(
                new AdjustmentSetResponse(11L, 3L, 2, 8L, OffsetDateTime.parse("2026-11-16T09:00:00+09:00")),
                List.of(new AdjustmentItemResponse(21L, 11L, "2026-05", null, new BigDecimal("-1500.5"), "환율"))));

        mockMvc.perform(post("/api/v1/cycles/3/adjustments").with(csrf()).header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON).content("""
                                {"items": [{"adjustment_item_period_month": "2026-05",
                                  "adjustment_item_amount": "-1500.5", "adjustment_item_reason": "환율"}]}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.set.adjustment_set_id").value("11"))
                .andExpect(jsonPath("$.data.set.adjustment_set_revision_no").value(2))
                .andExpect(jsonPath("$.data.items[0].adjustment_item_amount").value("-1500.5"))
                .andExpect(jsonPath("$.data.items[0].adjustment_item_account_key").isEmpty());
    }

    @Test
    void 시나리오_저장은_문자열_id를_받고_비교는_양쪽_id를_넘긴다() throws Exception {
        mockMvc.perform(post("/api/v1/scenarios").with(csrf()).header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON).content("""
                                {"scenario_name": "1차", "collection_cycle_id": "3", "template_id": "1"}
                                """))
                .andExpect(status().isCreated());
        verify(scenarioService).save(8L, new ScenarioRequest("1차", 3L, 1L));

        mockMvc.perform(get("/api/v1/scenario-comparisons").param("left_scenario_id", "4")
                        .param("right_scenario_id", "5").header("X-User-Id", "8"))
                .andExpect(status().isOk());
        verify(scenarioService).compare(8L, 4L, 5L);

        given(adjustmentService.history(eq(8L), any(Long.class))).willReturn(List.of());
        mockMvc.perform(get("/api/v1/adjustments").param("collection_cycle_id", "3").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.meta.next_cursor").isEmpty());
    }
}
