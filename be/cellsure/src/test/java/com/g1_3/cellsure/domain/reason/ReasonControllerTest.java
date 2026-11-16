package com.g1_3.cellsure.domain.reason;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.reason.controller.ReasonController;
import com.g1_3.cellsure.domain.reason.dto.AccountAmountResponse;
import com.g1_3.cellsure.domain.reason.dto.GapReasonResponse;
import com.g1_3.cellsure.domain.reason.dto.PlanningRevisionRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonGapResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(ReasonController.class)
class ReasonControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");
    static final String BODY = """
            {"reason_revision_content": "캠페인 집행 시점 변경", "gap_cell_ids": ["301", "302"]}
            """;
    static final ReasonView VIEW = new ReasonView(
            new GapReasonResponse(900L, 23L, 7L, AT),
            List.of(new ReasonRevisionResponse(950L, 900L, 1, ReasonKind.ORIGINAL, null, "캠페인 집행 시점 변경", 7L,
                    AT, null, AT, 1)),
            List.of(new ReasonGapResponse(1L, 950L, 301L), new ReasonGapResponse(2L, 950L, 302L)),
            List.of(new AccountAmountResponse("광고비", new BigDecimal("25000")),
                    new AccountAmountResponse("인건비", null)));

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    ReasonService reasonService;

    @MockitoBean
    ReviewRequestService reviewRequestService;

    @Test
    void 소명을_저장하면_201과_개정_연결_계정별_금액을_돌려준다() throws Exception {
        given(reasonService.create(eq(23L), eq(7L),
                eq(new ReasonRequest("캠페인 집행 시점 변경", List.of(301L, 302L))))).willReturn(VIEW);

        mockMvc.perform(post("/api/v1/versions/23/reasons").with(csrf())
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.reason.gap_reason_id").value("900"))
                .andExpect(jsonPath("$.data.revisions[0].reason_revision_reason_kind").value("ORIGINAL"))
                .andExpect(jsonPath("$.data.revisions[0].based_on_reason_revision_id").isEmpty())
                .andExpect(jsonPath("$.data.revisions[0].reason_revision_row_version").value(1))
                .andExpect(jsonPath("$.data.links[1].gap_cell_id").value("302"))
                .andExpect(jsonPath("$.data.account_amounts[0].data_row_account_key").value("광고비"))
                .andExpect(jsonPath("$.data.account_amounts[0].amount").value("25000"))
                .andExpect(jsonPath("$.data.account_amounts[1].amount").isEmpty());
    }

    @Test
    void 소명_목록은_한_페이지로_돌려준다() throws Exception {
        given(reasonService.list(23L, 7L)).willReturn(List.of(VIEW));

        mockMvc.perform(get("/api/v1/versions/23/reasons").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].reason.document_version_id").value("23"))
                .andExpect(jsonPath("$.meta.next_cursor").isEmpty());
    }

    @Test
    void 개정을_저장하면_201이다() throws Exception {
        given(reasonService.revise(eq(900L), eq(7L), eq(new ReasonRequest("캠페인 집행 시점 변경", List.of(301L, 302L)))))
                .willReturn(VIEW);

        mockMvc.perform(post("/api/v1/reasons/900/revisions").with(csrf())
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isCreated());
    }

    @Test
    void 다중_소명처럼_미결_규칙에_걸리면_409_DECISION_REQUIRED다() throws Exception {
        given(reasonService.create(eq(23L), eq(7L), eq(new ReasonRequest("캠페인 집행 시점 변경", List.of(301L, 302L)))))
                .willThrow(new BusinessException(ErrorCode.DECISION_REQUIRED));

        mockMvc.perform(post("/api/v1/versions/23/reasons").with(csrf())
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("DECISION_REQUIRED"));
    }

    @Test
    void 정리본을_저장하면_201이다() throws Exception {
        given(reasonService.addPlanningRevision(eq(900L), eq(8L), eq(new PlanningRevisionRequest(950L, "정리본"))))
                .willReturn(VIEW);

        mockMvc.perform(post("/api/v1/reasons/900/planning-revisions").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"based_on_reason_revision_id": "950", "reason_revision_content": "정리본"}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.reason.gap_reason_id").value("900"));
    }

    @Test
    void 검토_요청을_하면_201과_제출_사건_버전_원장을_돌려준다() throws Exception {
        given(reviewRequestService.submit(eq(23L), eq(7L), eq(new ReviewSubmitRequest(List.of(950L, 960L), 1))))
                .willReturn(new ReviewDecisionResponse(
                        new ReviewEventResponse(700L, 23L, 61L, ReviewAction.SUBMIT, WorkflowStatus.PENDING_REVIEW,
                                WorkflowStatus.PENDING_REVIEW, null, null, null, 7L, AT),
                        new DocumentVersionResponse(23L, 10L, 1L, null, 3, 501L, "", null,
                                WorkflowStatus.PENDING_REVIEW, 7L, AT, 22L, null, null, AT, 2),
                        new LedgerResponse(10L, 5L, 3L, 2026, null, 501L, "ORG-A OpEx 2026", AT, 2)));

        mockMvc.perform(post("/api/v1/versions/23/review-requests").with(csrf())
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"reason_revision_ids": ["950", "960"], "document_version_row_version": 1}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.event.review_event_id").value("700"))
                .andExpect(jsonPath("$.data.event.review_event_action").value("SUBMIT"))
                .andExpect(jsonPath("$.data.version.document_version_row_version").value(2))
                .andExpect(jsonPath("$.data.ledger.ledger_id").value("10"));
    }

    @Test
    void 사용자_헤더가_없으면_401이다() throws Exception {
        mockMvc.perform(get("/api/v1/versions/23/reasons"))
                .andExpect(status().isUnauthorized());
    }
}
