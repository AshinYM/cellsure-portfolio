package com.g1_3.cellsure.domain.version;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.version.controller.LedgerController;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.LineageResponse;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerFilter;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerPage;
import com.g1_3.cellsure.global.config.JacksonConfig;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@WebMvcTest(controllers = LedgerController.class)
@Import(JacksonConfig.class)
class LedgerControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");
    static final LedgerResponse LEDGER = new LedgerResponse(1L, 2L, 3L, 2026, null, 500L, "ORG-A OpEx 2026", AT, 4);

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    LedgerQueryService ledgerQueryService;

    @Test
    void 원장_목록은_필터와_커서를_넘기고_next_cursor를_meta에_싣는다() throws Exception {
        given(ledgerQueryService.list(eq(new LedgerFilter(2L, null, 2026)), eq(5L), eq(1)))
                .willReturn(new LedgerPage(List.of(LEDGER), "1"));

        mockMvc.perform(get("/api/v1/ledgers")
                        .param("organization_id", "2")
                        .param("ledger_planning_year", "2026")
                        .param("cursor", "5")
                        .param("page_size", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].ledger_id").value("1"))
                .andExpect(jsonPath("$.data[0].ledger_planning_year").value(2026))
                .andExpect(jsonPath("$.data[0].plan_review_event_id").isEmpty())
                .andExpect(jsonPath("$.data[0].current_review_event_id").value("500"))
                .andExpect(jsonPath("$.data[0].ledger_row_version").value(4))
                .andExpect(jsonPath("$.meta.next_cursor").value("1"));
    }

    @Test
    void 계보는_원장과_버전의_이전_버전_비교_기준을_담는다() throws Exception {
        DocumentVersionResponse v2 = new DocumentVersionResponse(22L, 1L, 8L, null, 2, 500L, "재제출", null, null,
                7L, AT, 21L, null, null, AT, 1);
        given(ledgerQueryService.lineage(1L)).willReturn(new LineageResponse(LEDGER, List.of(v2), List.of(), List.of()));

        mockMvc.perform(get("/api/v1/ledgers/1/lineage"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.ledger.ledger_id").value("1"))
                .andExpect(jsonPath("$.data.versions[0].document_version_version_no").value(2))
                .andExpect(jsonPath("$.data.versions[0].previous_document_version_id").value("21"))
                .andExpect(jsonPath("$.data.versions[0].comparison_baseline_review_event_id").value("500"))
                .andExpect(jsonPath("$.data.versions[0].superseded_by_document_version_id").isEmpty())
                .andExpect(jsonPath("$.data.review_events").isArray())
                .andExpect(jsonPath("$.data.files").isArray());
    }

    @Test
    void 없는_원장이면_NOT_FOUND() throws Exception {
        given(ledgerQueryService.lineage(any())).willThrow(new BusinessException(ErrorCode.NOT_FOUND));

        mockMvc.perform(get("/api/v1/ledgers/999/lineage"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    @Test
    void 숫자가_아닌_커서는_INVALID_REQUEST() throws Exception {
        mockMvc.perform(get("/api/v1/ledgers").param("cursor", "abc"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }
}
