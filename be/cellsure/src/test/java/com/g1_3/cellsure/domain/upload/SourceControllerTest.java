package com.g1_3.cellsure.domain.upload;

import static org.hamcrest.Matchers.containsString;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.upload.controller.SourceController;
import com.g1_3.cellsure.domain.upload.service.SourceService;
import com.g1_3.cellsure.domain.upload.service.SourceService.SourceFile;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(SourceController.class)
class SourceControllerTest {

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    SourceService sourceService;

    @Test
    void 원본을_바이너리로_내려주고_파일명을_인코딩한다() throws Exception {
        given(sourceService.source(7L, 23L)).willReturn(new SourceFile("ORG-A_3월.xlsx", new byte[] {1, 2, 3}));

        mockMvc.perform(get("/api/v1/versions/23/source").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(content().contentType("application/octet-stream"))
                .andExpect(header().string("Content-Disposition", containsString("filename*=UTF-8''ORG-A_3")))
                .andExpect(content().bytes(new byte[] {1, 2, 3}));
    }

    @Test
    void 권한이_없으면_JSON_오류로_403이다() throws Exception {
        given(sourceService.source(7L, 23L)).willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        mockMvc.perform(get("/api/v1/versions/23/source").header("X-User-Id", "7"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
    }
}
