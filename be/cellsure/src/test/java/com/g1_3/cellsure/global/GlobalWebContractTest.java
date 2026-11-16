package com.g1_3.cellsure.global;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.global.config.JacksonConfig;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

@AutoConfigureMockMvc(addFilters = false)
@WebMvcTest(controllers = GlobalWebContractTest.ContractTestController.class)
@Import({JacksonConfig.class, GlobalWebContractTest.ContractTestController.class})
class GlobalWebContractTest {

    @Autowired
    MockMvc mockMvc;

    @Test
    void 성공_응답은_envelope와_snake_case로_나가고_bigint와_numeric은_문자열이다() throws Exception {
        mockMvc.perform(get("/test/ok"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.error").doesNotExist())
                .andExpect(jsonPath("$.meta").isEmpty())
                .andExpect(jsonPath("$.data.sample_id").value("9007199254740993"))
                .andExpect(jsonPath("$.data.amount").value("1000"))
                .andExpect(jsonPath("$.data.row_version").value(1));
    }

    @Test
    void 목록_응답은_마지막_페이지면_next_cursor가_null이다() throws Exception {
        mockMvc.perform(get("/test/page"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(2))
                .andExpect(jsonPath("$.meta.next_cursor").isEmpty());
    }

    @Test
    void 업무_예외는_계약_코드와_상태로_나간다() throws Exception {
        mockMvc.perform(get("/test/self-review"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.data").isEmpty())
                .andExpect(jsonPath("$.error.code").value("SELF_REVIEW_FORBIDDEN"))
                .andExpect(jsonPath("$.meta").isEmpty());
    }

    @Test
    void row_version이_다르면_CONFLICT다() throws Exception {
        mockMvc.perform(get("/test/conflict"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
    }

    @Test
    void 숫자가_아닌_ID는_INVALID_REQUEST다() throws Exception {
        mockMvc.perform(get("/test/items/abc"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 없는_경로는_NOT_FOUND다() throws Exception {
        mockMvc.perform(get("/test/none"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    @Test
    void 예상하지_못한_예외는_원문_없이_INTERNAL_ERROR다() throws Exception {
        mockMvc.perform(get("/test/boom"))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.error.code").value("INTERNAL_ERROR"))
                .andExpect(jsonPath("$.error.message").value(ErrorCode.INTERNAL_ERROR.defaultMessage()));
    }

    record Sample(Long sampleId, BigDecimal amount, int rowVersion) {
    }

    @RestController
    static class ContractTestController {

        @GetMapping("/test/ok")
        ApiResponse<Sample> ok() {
            return ApiResponse.ok(new Sample(9007199254740993L, new BigDecimal("1E+3"), 1));
        }

        @GetMapping("/test/page")
        ApiResponse<List<String>> page() {
            return ApiResponse.page(List.of("a", "b"), null);
        }

        @GetMapping("/test/self-review")
        ApiResponse<Void> selfReview() {
            throw new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN);
        }

        @GetMapping("/test/conflict")
        ApiResponse<Void> conflict() {
            RowVersions.verify(1, 2);
            return ApiResponse.ok(null);
        }

        @GetMapping("/test/items/{id}")
        ApiResponse<Long> item(@PathVariable Long id) {
            return ApiResponse.ok(id);
        }

        @GetMapping("/test/boom")
        ApiResponse<Void> boom() {
            throw new IllegalStateException("민감 원문");
        }
    }
}
