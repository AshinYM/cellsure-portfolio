package com.g1_3.cellsure.domain.version;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.version.controller.VersionReviewController;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewHistoryResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewReasonResponse;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.domain.version.service.ReviewHistoryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(VersionReviewController.class)
class VersionReviewControllerTest {

    static final String BODY = """
            {"parse_run_id": "40", "document_version_row_version": 1}
            """;

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    VersionAccessService versionAccessService;

    @MockitoBean
    ReviewDecisionService reviewDecisionService;

    @MockitoBean
    ReviewHistoryService reviewHistoryService;

    @Test
    void 승인은_201과_사건_버전_원장을_돌려준다() throws Exception {
        given(reviewDecisionService.approve(21L, 40L, 1, 8L)).willReturn(approval());

        mockMvc.perform(post("/api/v1/versions/21/approvals").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.event.review_event_action").value("APPROVE"))
                .andExpect(jsonPath("$.data.event.review_event_id").value("501"))
                .andExpect(jsonPath("$.data.version.document_version_workflow_status").value("APPROVED"))
                .andExpect(jsonPath("$.data.version.document_version_row_version").value(2))
                .andExpect(jsonPath("$.data.ledger.current_review_event_id").value("501"));
    }

    @Test
    void 사용자_정보가_없으면_UNAUTHENTICATED() throws Exception {
        mockMvc.perform(post("/api/v1/versions/21/approvals").with(csrf())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"));
    }

    @Test
    void 필수_필드가_없으면_INVALID_REQUEST() throws Exception {
        mockMvc.perform(post("/api/v1/versions/21/approvals").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"parse_run_id\": \"40\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 올린_사람의_승인은_403_SELF_REVIEW_FORBIDDEN() throws Exception {
        given(reviewDecisionService.approve(anyLong(), anyLong(), anyInt(), eq(7L)))
                .willThrow(new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN));

        mockMvc.perform(post("/api/v1/versions/21/approvals").with(csrf())
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("SELF_REVIEW_FORBIDDEN"));
    }

    @Test
    void row_version_충돌은_409_CONFLICT() throws Exception {
        given(reviewDecisionService.approve(any(), any(), anyInt(), any()))
                .willThrow(new BusinessException(ErrorCode.CONFLICT));

        mockMvc.perform(post("/api/v1/versions/21/approvals").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
    }

    @Test
    void 반려는_사유와_함께_201이다() throws Exception {
        given(reviewDecisionService.reject(21L, 40L, "근거 부족", 1, 8L)).willReturn(approval());

        mockMvc.perform(post("/api/v1/versions/21/rejections").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"parse_run_id": "40", "review_event_review_comment": "근거 부족",
                                 "document_version_row_version": 1}
                                """))
                .andExpect(status().isCreated());
    }

    @Test
    void 철회는_사유_없이도_201이고_필수_필드가_없으면_INVALID_REQUEST() throws Exception {
        given(reviewDecisionService.revoke(21L, 501L, null, 2, 8L)).willReturn(approval());

        mockMvc.perform(post("/api/v1/versions/21/revocations").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"revoked_review_event_id\": \"501\", \"document_version_row_version\": 2}"))
                .andExpect(status().isCreated());
        mockMvc.perform(post("/api/v1/versions/21/revocations").with(csrf())
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"document_version_row_version\": 2}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 판단_이력은_사건과_당시_소명_연결을_돌려준다() throws Exception {
        var at = TestEntities.AT;
        given(reviewHistoryService.history(21L)).willReturn(new ReviewHistoryResponse(
                List.of(new ReviewEventResponse(600L, 21L, null, ReviewAction.SUPERSEDE,
                        WorkflowStatus.PENDING_REVIEW, WorkflowStatus.SUPERSEDED, null, null, null, 7L, at)),
                List.of(new ReviewReasonResponse(1L, 600L, 2L, 3L, null))));

        mockMvc.perform(get("/api/v1/versions/21/review-history").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.events[0].review_event_id").value("600"))
                .andExpect(jsonPath("$.data.events[0].review_event_action").value("SUPERSEDE"))
                .andExpect(jsonPath("$.data.events[0].parse_run_id").isEmpty())
                .andExpect(jsonPath("$.data.reasons[0].gap_reason_id").value("2"))
                .andExpect(jsonPath("$.data.reasons[0].planning_reason_revision_id").isEmpty());
    }

    @Test
    void 없는_버전의_판단_이력은_NOT_FOUND() throws Exception {
        given(reviewHistoryService.history(999L)).willThrow(new BusinessException(ErrorCode.NOT_FOUND));

        mockMvc.perform(get("/api/v1/versions/999/review-history").header("X-User-Id", "8"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    @Test
    void 다른_조직_버전의_판단_이력은_FORBIDDEN이고_조회하지_않는다() throws Exception {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireVersion(8L, 21L);

        mockMvc.perform(get("/api/v1/versions/21/review-history").header("X-User-Id", "8"))
                .andExpect(status().isForbidden());
        verifyNoInteractions(reviewHistoryService);
    }

    private static ReviewDecisionResponse approval() {
        var at = TestEntities.AT;
        return new ReviewDecisionResponse(
                new ReviewEventResponse(501L, 21L, 40L, ReviewAction.APPROVE, WorkflowStatus.PENDING_REVIEW,
                        WorkflowStatus.APPROVED, 500L, null, null, 8L, at),
                new DocumentVersionResponse(21L, 10L, 1L, null, 2, 500L, "", null, WorkflowStatus.APPROVED, 7L, at,
                        20L, null, null, at, 2),
                new LedgerResponse(10L, 2L, 3L, 2026, null, 501L, "ORG-A OpEx 2026", at, 2));
    }
}
