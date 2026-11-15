package com.g1_3.cellsure.domain.version;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.version.controller.LedgerController;
import com.g1_3.cellsure.domain.version.dto.BaselineResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.LineageResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.service.BaselineService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerFilter;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerPage;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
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
    VersionAccessService versionAccessService;

    @MockitoBean
    LedgerQueryService ledgerQueryService;

    @MockitoBean
    BaselineService baselineService;

    @Test
    void 원장_목록은_필터와_커서를_넘기고_next_cursor를_meta에_싣는다() throws Exception {
        given(ledgerQueryService.list(eq(new LedgerFilter(2L, null, 2026, null)), eq(5L), eq(1)))
                .willReturn(new LedgerPage(List.of(LEDGER), "1"));

        mockMvc.perform(get("/api/v1/ledgers").header("X-User-Id", "8")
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

        mockMvc.perform(get("/api/v1/ledgers/1/lineage").header("X-User-Id", "8"))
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

        mockMvc.perform(get("/api/v1/ledgers/999/lineage").header("X-User-Id", "8"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    @Test
    void 기준_버전은_원장_승인_사건_버전_수치_실행을_담는다() throws Exception {
        DocumentVersionResponse v1 = new DocumentVersionResponse(21L, 1L, 8L, null, 1, null, "", null, null,
                7L, AT, null, null, null, AT, 2);
        ReviewEventResponse approval = new ReviewEventResponse(501L, 21L, 40L, ReviewAction.APPROVE,
                WorkflowStatus.PENDING_REVIEW, WorkflowStatus.APPROVED, null, null, null, 8L, AT);
        given(baselineService.baseline(1L, null, null)).willReturn(new BaselineResponse(LEDGER, approval, v1,
                new ParseRunResponse(40L, 21L, 3L, "0.1.0", "SUCCEEDED", 10, 9, AT, AT)));

        mockMvc.perform(get("/api/v1/ledgers/1/baseline").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.review_event.review_event_id").value("501"))
                .andExpect(jsonPath("$.data.version.document_version_id").value("21"))
                .andExpect(jsonPath("$.data.parse_run.parse_run_id").value("40"))
                .andExpect(jsonPath("$.data.parse_run.parse_run_recognized_cell_count").value(9));
    }

    @Test
    void 시점_지정_기준_버전은_DECISION_REQUIRED() throws Exception {
        given(baselineService.baseline(1L, null, "2026-05-01"))
                .willThrow(new BusinessException(ErrorCode.DECISION_REQUIRED));

        mockMvc.perform(get("/api/v1/ledgers/1/baseline").header("X-User-Id", "8").param("as_of", "2026-05-01"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("DECISION_REQUIRED"));
    }

    @Test
    void 승인_목록은_사건과_next_cursor를_돌려준다() throws Exception {
        ReviewEventResponse approval = new ReviewEventResponse(501L, 21L, 40L, ReviewAction.APPROVE,
                WorkflowStatus.PENDING_REVIEW, WorkflowStatus.APPROVED, null, null, null, 8L, AT);
        given(baselineService.approvals(1L, null, 1)).willReturn(new Page<>(List.of(approval), "501"));

        mockMvc.perform(get("/api/v1/ledgers/1/approvals").header("X-User-Id", "8").param("page_size", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].review_event_action").value("APPROVE"))
                .andExpect(jsonPath("$.meta.next_cursor").value("501"));
    }

    @Test
    void 숫자가_아닌_커서는_INVALID_REQUEST() throws Exception {
        mockMvc.perform(get("/api/v1/ledgers").header("X-User-Id", "8").param("cursor", "abc"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 조직_담당자의_원장_목록은_볼_수_있는_조직으로_좁힌다() throws Exception {
        given(versionAccessService.visibleOrganizationIds(8L)).willReturn(Optional.of(Set.of(2L)));
        given(ledgerQueryService.list(eq(new LedgerFilter(null, null, null, Set.of(2L))), isNull(), isNull()))
                .willReturn(new LedgerPage(List.of(LEDGER), null));

        mockMvc.perform(get("/api/v1/ledgers").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].ledger_id").value("1"));
    }

    @Test
    void 사용자가_없으면_원장_목록은_UNAUTHENTICATED() throws Exception {
        mockMvc.perform(get("/api/v1/ledgers"))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(ledgerQueryService);
    }

    @ParameterizedTest
    @ValueSource(strings = {"lineage", "approvals", "baseline"})
    void 다른_조직_원장의_계보_승인목록_승인본은_FORBIDDEN이고_조회하지_않는다(String path) throws Exception {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireLedger(8L, 1L);

        mockMvc.perform(get("/api/v1/ledgers/1/" + path).header("X-User-Id", "8"))
                .andExpect(status().isForbidden());
        verifyNoInteractions(ledgerQueryService, baselineService);
    }
}
