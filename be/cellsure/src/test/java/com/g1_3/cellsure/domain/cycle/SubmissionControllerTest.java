package com.g1_3.cellsure.domain.cycle;

import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.cycle.controller.SubmissionController;
import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;
import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.response.CursorPage;

@ApiControllerTest(SubmissionController.class)
class SubmissionControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    SubmissionService submissionService;

    @Test
    void 제출_현황은_대상마다_한_항목이고_review_events를_snake_case로_준다() throws Exception {
        given(submissionService.list(8L, 4L, null, "PENDING_REVIEW", null, null)).willReturn(new CursorPage<>(
                List.of(new SubmissionResponse(new CycleTargetResponse(70L, 4L, 10L, AT), null, List.of(), List.of(),
                        List.of(), List.of(), List.of())), null));

        mockMvc.perform(get("/api/v1/submissions").param("collection_cycle_id", "4")
                        .param("workflow_status", "PENDING_REVIEW").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].target.cycle_target_id").value("70"))
                .andExpect(jsonPath("$.data[0].review_events").isArray())
                .andExpect(jsonPath("$.meta.next_cursor").isEmpty());
    }
}
