package com.g1_3.cellsure.domain.version;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.version.controller.VersionReviewController;
import com.g1_3.cellsure.domain.version.dto.ApprovalResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.service.ApprovalService;
import com.g1_3.cellsure.global.config.JacksonConfig;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@WebMvcTest(controllers = VersionReviewController.class)
@Import(JacksonConfig.class)
class VersionReviewControllerTest {

    static final String BODY = """
            {"parse_run_id": "40", "document_version_row_version": 1}
            """;

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    ApprovalService approvalService;

    @Test
    void 승인은_201과_사건_버전_원장을_돌려준다() throws Exception {
        given(approvalService.approve(21L, 40L, 1, 8L)).willReturn(approval());

        mockMvc.perform(post("/api/v1/versions/21/approvals")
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
        mockMvc.perform(post("/api/v1/versions/21/approvals")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"));
    }

    @Test
    void 필수_필드가_없으면_INVALID_REQUEST() throws Exception {
        mockMvc.perform(post("/api/v1/versions/21/approvals")
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"parse_run_id\": \"40\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 올린_사람의_승인은_403_SELF_REVIEW_FORBIDDEN() throws Exception {
        given(approvalService.approve(anyLong(), anyLong(), anyInt(), eq(7L)))
                .willThrow(new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN));

        mockMvc.perform(post("/api/v1/versions/21/approvals")
                        .header("X-User-Id", "7")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("SELF_REVIEW_FORBIDDEN"));
    }

    @Test
    void row_version_충돌은_409_CONFLICT() throws Exception {
        given(approvalService.approve(any(), any(), anyInt(), any()))
                .willThrow(new BusinessException(ErrorCode.CONFLICT));

        mockMvc.perform(post("/api/v1/versions/21/approvals")
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
    }

    private static ApprovalResponse approval() {
        var at = TestEntities.AT;
        return new ApprovalResponse(
                new ReviewEventResponse(501L, 21L, 40L, ReviewAction.APPROVE, WorkflowStatus.PENDING_REVIEW,
                        WorkflowStatus.APPROVED, 500L, null, null, 8L, at),
                new DocumentVersionResponse(21L, 10L, 1L, null, 2, 500L, "", null, WorkflowStatus.APPROVED, 7L, at,
                        20L, null, null, at, 2),
                new LedgerResponse(10L, 2L, 3L, 2026, null, 501L, "ORG-A OpEx 2026", at, 2));
    }
}
