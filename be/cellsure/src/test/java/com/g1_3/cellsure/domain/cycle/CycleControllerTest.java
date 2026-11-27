package com.g1_3.cellsure.domain.cycle;

import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.cycle.controller.CycleController;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.cycle.service.CycleService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.response.CursorPage;

@ApiControllerTest(CycleController.class)
class CycleControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    CycleCloseService cycleCloseService;

    @MockitoBean
    CycleService cycleService;

    @Test
    void 회차_목록은_ID를_문자열로_주고_다음_커서를_meta에_싣는다() throws Exception {
        given(cycleService.list(7L, null, 1)).willReturn(new CursorPage<>(List.of(CycleServiceTest.cycle(3L)), "3"));

        mockMvc.perform(get("/api/v1/cycles").param("page_size", "1").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].collection_cycle_id").value("3"))
                .andExpect(jsonPath("$.data[0].collection_cycle_status").value("OPEN"))
                .andExpect(jsonPath("$.meta.next_cursor").value("3"));
    }
}
