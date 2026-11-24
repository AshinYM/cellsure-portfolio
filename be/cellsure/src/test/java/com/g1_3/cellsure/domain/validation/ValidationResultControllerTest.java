package com.g1_3.cellsure.domain.validation;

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

import com.g1_3.cellsure.domain.validation.controller.ValidationResultController;
import com.g1_3.cellsure.domain.validation.dto.MetricResponse;
import com.g1_3.cellsure.domain.validation.service.ValidationResultService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(ValidationResultController.class)
class ValidationResultControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-18T00:00:00+09:00");

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    ValidationResultService validationResultService;

    @Test
    void 지표_9개_필드와_상태_설명을_반환한다() throws Exception {
        given(validationResultService.list(8L, "S02")).willReturn(List.of(
                new MetricResponse("S02", null, "read_accuracy", 7L, null, 99, 100, "0.990000", AT, "measured",
                        null),
                new MetricResponse("S02", null, "unit_conversion_accuracy", null, null, null, null, null, AT, "no_case",
                        "해당 사례 없음")));

        mockMvc.perform(get("/api/v1/validation-results").param("dataset_id", "S02").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].dataset_id").value("S02"))
                .andExpect(jsonPath("$.data[0].mlflow_run_id").isEmpty())
                .andExpect(jsonPath("$.data[0].template_id").value("7"))
                .andExpect(jsonPath("$.data[0].document_version_id").isEmpty())
                .andExpect(jsonPath("$.data[0].numerator").value(99))
                .andExpect(jsonPath("$.data[0].ratio").value("0.990000"))
                .andExpect(jsonPath("$.data[0].status").value("measured"))
                .andExpect(jsonPath("$.data[1].ratio").isEmpty())
                .andExpect(jsonPath("$.data[1].note").value("해당 사례 없음"));
    }

    @Test
    void 경영기획이_아니면_403() throws Exception {
        given(validationResultService.list(9L, null)).willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        mockMvc.perform(get("/api/v1/validation-results").header("X-User-Id", "9"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
    }
}
