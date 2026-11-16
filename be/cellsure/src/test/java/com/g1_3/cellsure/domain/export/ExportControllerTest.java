package com.g1_3.cellsure.domain.export;

import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.export.controller.ExportController;
import com.g1_3.cellsure.domain.export.service.ExportService;
import com.g1_3.cellsure.domain.export.service.ExportService.ExportFile;
import com.g1_3.cellsure.global.auth.ApiControllerTest;

/** API-AG-08 승인 숫자 원래 양식 .xlsx 내려받기(CELL-95). */
@ApiControllerTest(ExportController.class)
class ExportControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    ExportService exportService;

    @Test
    void 승인본_하나를_xlsx_첨부_파일로_돌려준다() throws Exception {
        given(exportService.export(8L, List.of(30L))).willReturn(new ExportFile("승인본_조직A.xlsx", new byte[] {1, 2}));

        mockMvc.perform(post("/api/v1/exports").with(csrf()).header("X-User-Id", "8").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"review_event_ids\": [\"30\"]}"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Type",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
                .andExpect(header().string("Content-Disposition",
                        org.hamcrest.Matchers.containsString("filename*=UTF-8''")))
                .andExpect(content().bytes(new byte[] {1, 2}));
    }

    @Test
    void 식별자가_숫자가_아니면_INVALID_REQUEST이고_내려받지_않는다() throws Exception {
        mockMvc.perform(post("/api/v1/exports").with(csrf()).header("X-User-Id", "8").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"review_event_ids\": [\"abc\"]}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        verifyNoInteractions(exportService);
    }
}
