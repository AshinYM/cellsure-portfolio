package com.g1_3.cellsure.domain.agent.service;

import java.util.Comparator;
import java.util.List;

import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * 확정된 Agent 제안을 실제 업무로 실행한다(CELL-200). 확정하는 사람의 권한으로 기존 서비스를 부르므로
 * 자기 승인 금지·row_version·마감 회차 차단 같은 기존 규칙이 그대로 적용된다.
 * 제안 관리(만들기·조회·확정 기록, AgentProposalService)와 나눠, 다른 도메인을 부르는 일은 여기에만 둔다.
 */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class AgentProposalExecutor {

    static final String AGGREGATE_CLOSE_REASON = "Agent 집계 확정 제안을 확정";

    private final ReasonService reasonService;
    private final ReviewRequestService reviewRequestService;
    private final ReviewDecisionService reviewDecisionService;
    private final DocumentVersionRepository documentVersionRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final UserQueryService userQueryService;
    private final CycleCloseService cycleCloseService;
    private final JsonMapper jsonMapper;

    public AgentProposalExecutor(ReasonService reasonService, ReviewRequestService reviewRequestService,
            ReviewDecisionService reviewDecisionService, DocumentVersionRepository documentVersionRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, UserQueryService userQueryService,
            CycleCloseService cycleCloseService, JsonMapper jsonMapper) {
        this.reasonService = reasonService;
        this.reviewRequestService = reviewRequestService;
        this.reviewDecisionService = reviewDecisionService;
        this.documentVersionRepository = documentVersionRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.userQueryService = userQueryService;
        this.cycleCloseService = cycleCloseService;
        this.jsonMapper = jsonMapper;
    }

    /** 기존 서비스를 확정하는 사람의 권한으로 부른다. 같은 트랜잭션이라 중간에 실패하면 모두 되돌린다. */
    public JsonNode execute(String kind, JsonNode p, long actorId) {
        ObjectNode out = jsonMapper.createObjectNode();
        switch (kind) {
            case ProposalPayloads.SUBMIT_REASON -> {
                long versionId = ProposalPayloads.requireLong(p, "document_version_id");
                ReasonView view = reasonService.create(versionId, actorId,
                        new ReasonRequest(p.get("content").asString(), ProposalPayloads.longs(p, "gap_cell_ids")));
                ReasonRevisionResponse revision = view.revisions().stream()
                        .max(Comparator.comparingInt(ReasonRevisionResponse::reasonRevisionRevisionNo)).orElseThrow();
                // 소명 저장은 버전 행을 바꾸지 않지만, 검토 요청 직전에 현재 row_version을 다시 읽는다(AX 실행기와 같다).
                documentVersionRepository.flush();
                int rowVersion = documentVersionRepository.findById(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND)).getRowVersion();
                ReviewDecisionResponse decision = reviewRequestService.submit(versionId, actorId,
                        new ReviewSubmitRequest(List.of(revision.reasonRevisionId()), rowVersion));
                out.put("gap_reason_id", view.reason().gapReasonId());
                out.put("reason_revision_id", revision.reasonRevisionId());
                out.put("review_event_id", decision.event().reviewEventId());
                out.put("version_status", decision.version().documentVersionWorkflowStatus().name());
            }
            case ProposalPayloads.REVIEW_DECISION -> {
                long versionId = ProposalPayloads.requireLong(p, "document_version_id");
                Long parseRunId = parsedDataQueryRepository.findLatestSucceededParseRunId(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.PROCESSING_FAILED, "성공한 파싱 결과가 없습니다."));
                int rowVersion = documentVersionRepository.findById(versionId)
                        .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND)).getRowVersion();
                ReviewDecisionResponse decision = ProposalPayloads.APPROVE.equals(p.get("decision").asString())
                        ? reviewDecisionService.approve(versionId, parseRunId, rowVersion, actorId)
                        : reviewDecisionService.reject(versionId, parseRunId, p.get("content").asString(), rowVersion,
                                actorId);
                out.put("review_event_id", decision.event().reviewEventId());
                out.put("version_status", decision.version().documentVersionWorkflowStatus().name());
            }
            default -> {
                userQueryService.requirePlanner(actorId);
                long cycleId = ProposalPayloads.requireLong(p, "collection_cycle_id");
                if (ProposalPayloads.CONFIRM.equals(p.get("decision").asString())) {
                    // 집계 확정 = 실제 회차 마감(PingPong 계약 B). 이미 마감이면 409 → FAILED 행으로 남는다.
                    CycleResponse closed = cycleCloseService.closeForAggregate(actorId, cycleId, AGGREGATE_CLOSE_REASON);
                    out.put("collection_cycle_id", closed.collectionCycleId());
                    out.put("collection_cycle_status", closed.collectionCycleStatus());
                } else {
                    // 보류는 결정만 기록한다. 보류 대상 부서 알림은 AX가 보낸다.
                    out.put("recorded_only", true);
                    out.put("note", "보류 결정을 기록했습니다.");
                }
            }
        }
        return out;
    }
}
