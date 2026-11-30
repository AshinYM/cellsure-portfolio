package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.SimpleTransactionStatus;
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.agent.dto.AgentProposalRequests;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository.AgentProposalRow;
import com.g1_3.cellsure.domain.agent.service.AgentProposalExecutor;
import com.g1_3.cellsure.domain.agent.service.AgentProposalService;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.reason.dto.GapReasonResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** CELL-200: 확정하면 기존 서비스를 확정하는 사람의 권한으로 부르고, 업무 규칙 실패는 FAILED로 남긴다. DB 없이 가짜로. */
class AgentProposalServiceTest {

    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-25T08:00:00Z"), ZoneOffset.UTC);
    static final long MEMBER = 8;
    static final long PLANNER = 1;

    AgentProposalRepository proposals = mock(AgentProposalRepository.class);
    ReasonService reasonService = mock(ReasonService.class);
    ReviewRequestService reviewRequestService = mock(ReviewRequestService.class);
    ReviewDecisionService reviewDecisionService = mock(ReviewDecisionService.class);
    DocumentVersionRepository versions = mock(DocumentVersionRepository.class);
    ParsedDataQueryRepository parsed = mock(ParsedDataQueryRepository.class);
    AgentProposalService service;

    @BeforeEach
    void setUp() {
        PlatformTransactionManager tm = mock(PlatformTransactionManager.class);
        given(tm.getTransaction(any())).willReturn(new SimpleTransactionStatus());
        UserQueryService users = mock(UserQueryService.class);
        AgentProposalExecutor executor = new AgentProposalExecutor(reasonService, reviewRequestService,
                reviewDecisionService, versions, parsed, users, mock(CycleCloseService.class), JSON);
        service = new AgentProposalService(proposals, executor, mock(VersionAccessService.class), users,
                mock(AuditEventRepository.class), mock(NotificationService.class), new TransactionTemplate(tm), JSON,
                CLOCK);
        // 확정 권한 판정은 AgentProposalDecidersIntegrationTest(실제 DB)에서 본다. 여기서는 통과시킨다.
        given(proposals.isDepartmentDecider(anyLong(), anyLong())).willReturn(true);
        given(proposals.isActivePlanner(anyLong())).willReturn(true);
        DocumentVersion version = mock(DocumentVersion.class);
        given(version.getRowVersion()).willReturn(5);
        given(versions.findById(5102L)).willReturn(Optional.of(version));
    }

    @Test
    void 소명_제출을_확정하면_확정한_사람으로_소명을_쓰고_마지막_개정으로_검토를_요청한다() {
        pending(41, "SUBMIT_REASON", MEMBER, Map.of("document_version_id", "5102", "gap_cell_ids", List.of("6101", 6102),
                "content", "Agent 원안"));
        ReasonView view = mock(ReasonView.class);
        given(view.reason()).willReturn(new GapReasonResponse(77L, 5102L, MEMBER, null));
        List<ReasonRevisionResponse> revisions = List.of(revision(900, 1), revision(901, 2));
        given(view.revisions()).willReturn(revisions);
        given(reasonService.create(eq(5102L), eq(MEMBER), any())).willReturn(view);
        ReviewDecisionResponse submitted = decision(55, WorkflowStatus.PENDING_REVIEW);
        given(reviewRequestService.submit(eq(5102L), eq(MEMBER), any())).willReturn(submitted);

        service.confirm(MEMBER, 41, new AgentProposalRequests.Confirm("사람이 고친 본문", 1));

        ArgumentCaptor<ReasonRequest> reason = ArgumentCaptor.forClass(ReasonRequest.class);
        verify(reasonService).create(eq(5102L), eq(MEMBER), reason.capture());
        assertThat(reason.getValue().reasonRevisionContent()).isEqualTo("사람이 고친 본문");   // 고친 본문으로
        assertThat(reason.getValue().gapCellIds()).containsExactly(6101L, 6102L);
        ArgumentCaptor<ReviewSubmitRequest> submit = ArgumentCaptor.forClass(ReviewSubmitRequest.class);
        verify(reviewRequestService).submit(eq(5102L), eq(MEMBER), submit.capture());
        assertThat(submit.getValue().reasonRevisionIds()).containsExactly(901L);   // 가장 마지막 개정
        assertThat(submit.getValue().documentVersionRowVersion()).isEqualTo(5);    // 실행 직전에 읽은 값
        JsonNode result = decided(41, "CONFIRMED");
        assertThat(result.get("review_event_id").asLong()).isEqualTo(55);
        assertThat(result.get("version_status").asString()).isEqualTo("PENDING_REVIEW");
    }

    @Test
    void 승인_반려를_확정하면_최신_파싱_실행과_row_version으로_부른다() {
        given(parsed.findLatestSucceededParseRunId(5102L)).willReturn(Optional.of(3301L));
        ReviewDecisionResponse rejected = decision(56, WorkflowStatus.REJECTED);
        given(reviewDecisionService.reject(eq(5102L), eq(3301L), any(), eq(5), eq(PLANNER))).willReturn(rejected);
        pending(42, "REVIEW_DECISION", PLANNER, Map.of("document_version_id", 5102, "decision", "REJECT",
                "content", "지속성이 없습니다"));

        service.confirm(PLANNER, 42, null);

        verify(reviewDecisionService).reject(5102L, 3301L, "지속성이 없습니다", 5, PLANNER);
        verify(reviewDecisionService, never()).approve(anyLong(), anyLong(), anyInt(), anyLong());
        assertThat(decided(42, "CONFIRMED").get("version_status").asString()).isEqualTo("REJECTED");
    }

    @Test
    void 업무_규칙으로_실패하면_실행은_되돌리고_실패와_이유를_남긴다() {
        given(parsed.findLatestSucceededParseRunId(5102L)).willReturn(Optional.of(3301L));
        given(reviewDecisionService.approve(5102L, 3301L, 5, PLANNER))
                .willThrow(new BusinessException(ErrorCode.SELF_REVIEW_FORBIDDEN, "직접 올린 파일은 승인하거나 반려할 수 없습니다."));
        pending(43, "REVIEW_DECISION", PLANNER, Map.of("document_version_id", 5102, "decision", "APPROVE",
                "content", "모두 충족"));

        service.confirm(PLANNER, 43, null);

        JsonNode error = decided(43, "FAILED");
        assertThat(error.get("error").asString()).isEqualTo("SELF_REVIEW_FORBIDDEN");   // 기존 규칙이 그대로 적용된다
        verify(proposals, never()).decide(eq(43L), eq("CONFIRMED"), anyLong(), any(), any(), any());
    }

    @Test
    void 확정할_수_없는_제안은_실패로_남기지_않고_거절한다() {
        pending(44, "REVIEW_DECISION", PLANNER, Map.of("document_version_id", 5102, "decision", "APPROVE", "content", "x"));

        given(proposals.isActivePlanner(MEMBER)).willReturn(false);
        assertThatThrownBy(() -> service.confirm(MEMBER, 44, null))   // 기획 제안을 부서 사용자가(확정 권한 없음)
                .isInstanceOf(BusinessException.class);
        assertThatThrownBy(() -> service.confirm(PLANNER, 44, new AgentProposalRequests.Confirm(" ", null)))
                .isInstanceOf(BusinessException.class);   // 빈 본문으로 고치기
        verify(proposals, never()).decide(anyLong(), any(), anyLong(), any(), any(), any());
        verify(reviewDecisionService, never()).approve(anyLong(), anyLong(), anyInt(), anyLong());
    }

    // ---- 도우미 ------------------------------------------------------------------

    private void pending(long id, String kind, long owner, Map<String, Object> payload) {
        AgentProposalRow row = new AgentProposalRow(id, kind, "PENDING", owner, "ax-mcp/agent", "요약", 5102L, null,
                JSON.valueToTree(payload), null, null, null, null, null, 1);
        given(proposals.findByIdForUpdate(id)).willReturn(Optional.of(row));
        given(proposals.findById(id)).willReturn(Optional.of(row));
    }

    private JsonNode decided(long id, String status) {
        ArgumentCaptor<JsonNode> result = ArgumentCaptor.forClass(JsonNode.class);
        verify(proposals).decide(eq(id), eq(status), anyLong(), any(), result.capture(), any());
        return result.getValue();
    }

    private static ReasonRevisionResponse revision(long id, int no) {
        ReasonRevisionResponse r = mock(ReasonRevisionResponse.class);
        given(r.reasonRevisionId()).willReturn(id);
        given(r.reasonRevisionRevisionNo()).willReturn(no);
        return r;
    }

    private static ReviewDecisionResponse decision(long eventId, WorkflowStatus status) {
        ReviewEventResponse event = mock(ReviewEventResponse.class);
        given(event.reviewEventId()).willReturn(eventId);
        DocumentVersionResponse version = mock(DocumentVersionResponse.class);
        given(version.documentVersionWorkflowStatus()).willReturn(status);
        return new ReviewDecisionResponse(event, version, null);
    }
}
