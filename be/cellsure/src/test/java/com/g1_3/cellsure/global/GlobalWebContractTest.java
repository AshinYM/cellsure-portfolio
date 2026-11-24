package com.g1_3.cellsure.global;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.MultipartFile;

import com.g1_3.cellsure.global.config.JacksonConfig;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;
import com.g1_3.cellsure.global.response.ApiResponse;

@ExtendWith(OutputCaptureExtension.class)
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
    void 업로드_차단은_422와_UPLOAD_BLOCKED_및_위치별_details로_나간다() throws Exception {
        mockMvc.perform(get("/test/blocked"))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.error.code").value("UPLOAD_BLOCKED"))
                .andExpect(jsonPath("$.error.details.length()").value(2))
                .andExpect(jsonPath("$.error.details[0].issue_type").value("CODE_NOT_FOUND"))
                .andExpect(jsonPath("$.error.details[0].sheet").value("OpEx"))
                .andExpect(jsonPath("$.error.details[0].cell").value("J7"))
                .andExpect(jsonPath("$.error.details[0].message").value("코드표에 없는 예산코드입니다."))
                .andExpect(jsonPath("$.error.details[1].cell").isEmpty());
    }

    @Test
    void 소명_누락은_409와_REASON_INCOMPLETE_및_누락_갭_ID만_details로_나간다() throws Exception {
        mockMvc.perform(get("/test/reason-incomplete"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("REASON_INCOMPLETE"))
                .andExpect(jsonPath("$.error.details.length()").value(2))
                .andExpect(jsonPath("$.error.details[0].gap_cell_id").value("42"))
                .andExpect(jsonPath("$.error.details[1].gap_cell_id").value("43"))
                .andExpect(jsonPath("$.error.details[0].issue_type").doesNotExist());
    }

    @Test
    void details가_없는_오류에는_details_필드가_없다() throws Exception {
        mockMvc.perform(get("/test/self-review"))
                .andExpect(jsonPath("$.error.details").doesNotExist());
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

    @Test
    void 업로드에_file_파트가_없으면_INVALID_REQUEST다() throws Exception {
        mockMvc.perform(multipart("/test/upload").param("ledger_id", "1"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 업로드_크기를_넘으면_INVALID_REQUEST와_크기_안내다() throws Exception {
        mockMvc.perform(get("/test/too-large"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"))
                .andExpect(jsonPath("$.error.message").value("업로드 파일이 허용 크기를 넘었습니다."));
    }

    @Test
    void 업무_예외는_요청_경로와_코드를_서버_로그에_남긴다(CapturedOutput output) throws Exception {
        mockMvc.perform(get("/test/self-review"));

        assertThat(output).contains("GET /test/self-review").contains("403 SELF_REVIEW_FORBIDDEN");
    }

    @Test
    void 잘못된_요청은_예외_종류를_서버_로그에_남기고_예외_원문은_남기지_않는다(CapturedOutput output) throws Exception {
        mockMvc.perform(get("/test/items/secret-value"));

        assertThat(output).contains("GET /test/items/secret-value")
                .contains("400 INVALID_REQUEST")
                .contains("MethodArgumentTypeMismatchException")
                .doesNotContain("Failed to convert");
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

        @GetMapping("/test/blocked")
        ApiResponse<Void> blocked() {
            throw new BusinessException(ErrorCode.UPLOAD_BLOCKED, "형식 오류 2건", List.of(
                    new ErrorDetail.UploadBlock("CODE_NOT_FOUND", "OpEx", "J7", "코드표에 없는 예산코드입니다."),
                    new ErrorDetail.UploadBlock("SHEET_MISSING", "매출", null, "시트가 없습니다.")));
        }

        @GetMapping("/test/reason-incomplete")
        ApiResponse<Void> reasonIncomplete() {
            throw new BusinessException(ErrorCode.REASON_INCOMPLETE, "소명 누락 2건", List.of(
                    new ErrorDetail.MissingReason(42L), new ErrorDetail.MissingReason(43L)));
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

        @PostMapping(value = "/test/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
        ApiResponse<String> upload(@RequestPart("file") MultipartFile file) {
            return ApiResponse.ok(file.getOriginalFilename());
        }

        @GetMapping("/test/too-large")
        ApiResponse<Void> tooLarge() {
            throw new MaxUploadSizeExceededException(1);
        }
    }
}
