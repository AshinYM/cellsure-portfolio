package com.g1_3.cellsure.domain.upload;

import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.upload.controller.ParseViewController;
import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.dto.GridPage;
import com.g1_3.cellsure.domain.upload.dto.GridResponse;
import com.g1_3.cellsure.domain.upload.dto.RecognitionResponse;
import com.g1_3.cellsure.domain.upload.dto.SheetResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.service.ParseViewService;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(ParseViewController.class)
class ParseViewControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");
    static final ParseRunResponse RUN = new ParseRunResponse(61L, 23L, 31L, "workbook-parser/1", "SUCCEEDED", 120,
            118, AT, AT);
    static final GridResponse GRID = new GridResponse(23L, 61L,
            List.of(new SheetResponse(80L, 61L, "OpEx", 1, "DETAIL", null)),
            List.of(new DataRowResponse(101L, 61L, 80L, 5L, 12, "K-1", "광고비", null, "DETAIL", null, null)),
            List.of(new CellResponse(501L, 61L, 101L, "F12", null, null, "MONTH", "ESTIMATE", "AMOUNT",
                    "KRW_THOUSAND", new BigDecimal("25000"), "25,000", BigDecimal.ONE, "NEEDS_REVIEW")));

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    ParseViewService parseViewService;

    @Test
    void 양식_목록은_ID를_문자열로_돌려준다() throws Exception {
        given(parseViewService.templates(7L)).willReturn(List.of(
                new TemplateResponse(3L, "ATTACHMENT_1", "첨부1", "TEAM", true, "FULL_REVIEW", AT, 1)));

        mockMvc.perform(get("/api/v1/templates").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].template_id").value("3"))
                .andExpect(jsonPath("$.data[0].template_workflow_scope").value("FULL_REVIEW"));
    }

    @Test
    void 인식_결과는_인식률을_문자열로_돌려준다() throws Exception {
        given(parseViewService.recognition(7L, 23L)).willReturn(new RecognitionResponse(RUN,
                new DocumentVersionResponse(23L, 10L, 900L, null, 1, null, "", 3, WorkflowStatus.PENDING_REVIEW, 7L,
                        AT, null, null, null, AT, 1),
                31L, new BigDecimal("0.9833"), List.of()));

        mockMvc.perform(get("/api/v1/versions/23/recognition").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.parse_run.parse_run_id").value("61"))
                .andExpect(jsonPath("$.data.template_revision_id").value("31"))
                .andExpect(jsonPath("$.data.recognition_rate").value("0.9833"))
                .andExpect(jsonPath("$.data.issues").isEmpty());
    }

    @Test
    void 격자는_다음_커서를_meta에_싣는다() throws Exception {
        given(parseViewService.grid(7L, 61L, null, null, 1)).willReturn(new GridPage(GRID, 101L));

        mockMvc.perform(get("/api/v1/parse-runs/61/grid").param("page_size", "1").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.document_version_id").value("23"))
                .andExpect(jsonPath("$.data.rows[0].data_row_source_row").value(12))
                .andExpect(jsonPath("$.data.cells[0].cell_value_recognition_status").value("NEEDS_REVIEW"))
                .andExpect(jsonPath("$.meta.next_cursor").value("101"));
    }

    @Test
    void 셀_추적은_셀과_원천_위치를_돌려준다() throws Exception {
        given(parseViewService.cell(7L, 501L)).willReturn(GRID);

        mockMvc.perform(get("/api/v1/cells/501").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.sheets[0].version_sheet_sheet_name").value("OpEx"))
                .andExpect(jsonPath("$.data.cells[0].cell_value_source_cell").value("F12"));
    }

    @Test
    void 없는_양식_개정은_404다() throws Exception {
        given(parseViewService.templateDetail(7L, 3L, 99L)).willThrow(new BusinessException(ErrorCode.NOT_FOUND));

        mockMvc.perform(get("/api/v1/templates/3/revisions/99").header("X-User-Id", "7"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }
}
