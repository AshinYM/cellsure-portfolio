package com.g1_3.cellsure.domain.gap;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.LocalDate;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.gap.controller.GapPolicyController;
import com.g1_3.cellsure.domain.gap.dto.PolicyRevisionRequest;
import com.g1_3.cellsure.domain.gap.dto.PolicyView;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;

@ApiControllerTest(GapPolicyController.class)
class GapPolicyControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    GapPolicyService gapPolicyService;

    @Test
    void 회차_기준을_조회한다() throws Exception {
        given(gapPolicyService.policies(8L, 4L)).willReturn(new PolicyView(
                new CycleResponse(4L, 2026, LocalDate.of(2026, 3, 1), 1L, null, "OPEN", null, null, GapPolicyServiceTest.AT, 1),
                GapPolicyServiceTest.policy(1L, 1), null));

        mockMvc.perform(get("/api/v1/gap-policies").param("collection_cycle_id", "4").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.current_cycle.collection_cycle_collection_month").value("2026-03-01"))
                .andExpect(jsonPath("$.data.current_policy.gap_policy_rate_threshold").value("0.1"))
                .andExpect(jsonPath("$.data.planned_policy").isEmpty());
    }

    @Test
    void 새_기준을_저장하면_201이다() throws Exception {
        given(gapPolicyService.revise(eq(8L), eq(4L),
                eq(new PolicyRevisionRequest(new BigDecimal("0.15"), null, "OR"))))
                .willReturn(GapPolicyServiceTest.policy(3L, 3));

        mockMvc.perform(post("/api/v1/gap-policies").with(csrf()).param("collection_cycle_id", "4")
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"gap_policy_rate_threshold": "0.15", "gap_policy_amount_threshold": null,
                                 "gap_policy_threshold_operator": "OR"}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.gap_policy_id").value("3"))
                .andExpect(jsonPath("$.data.gap_policy_revision_no").value(3));
    }
}
