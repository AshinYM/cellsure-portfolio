package com.g1_3.cellsure.domain.agent.service;

import java.util.Comparator;
import java.util.List;
import java.util.Objects;
import java.util.regex.Pattern;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.agent.dto.AgentMessageDtos;
import com.g1_3.cellsure.domain.agent.dto.AgentProposalResponse;
import com.g1_3.cellsure.domain.agent.repository.AgentMessageRepository;
import com.g1_3.cellsure.domain.agent.repository.AgentMessageRepository.NewMessage;
import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * A2A 대화 기록과 대화방(CELL-216). AX의 A2A Task는 Agent 프로세스 메모리에만 있어서 사람이 근거로 볼 수 없었다.
 * AX가 메시지를 보낼 때마다 BE에 한 줄씩 남기고(서비스 키, 사용자 대신 없이), 사람은 볼 수 있는 업무 건의 대화만 읽는다.
 * - 대화방 = 문서 버전 하나 또는 수집 회차 하나. 회차(전사 집계)는 경영기획만
 * - 대화방에는 그 건의 제안 가운데 내가 확정할 수 있는 것만 함께 준다(AgentProposalService와 같은 기준)
 * - 기록은 고치거나 지우지 않는다(근거이므로)
 */
@Service
public class AgentMessageService {

    static final int MAX_AGENT = 100;
    static final int MAX_TEXT = 4000;
    static final int MAX_TASK_ID = 100;
    static final Pattern KIND = Pattern.compile("^[A-Z][A-Z0-9_]{0,63}$");

    private final AgentMessageRepository messages;
    private final AgentProposalRepository proposals;
    private final VersionAccessService versionAccessService;
    private final UserQueryService userQueryService;

    public AgentMessageService(AgentMessageRepository messages, AgentProposalRepository proposals,
            VersionAccessService versionAccessService, UserQueryService userQueryService) {
        this.messages = messages;
        this.proposals = proposals;
        this.versionAccessService = versionAccessService;
        this.userQueryService = userQueryService;
    }

    // ---- 기록(서비스) -----------------------------------------------------------

    @Transactional
    public AgentMessageDtos.Message record(String service, AgentMessageDtos.Create request) {
        if (request == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "본문이 필요합니다.");
        }
        Long versionId = request.documentVersionId();
        Long cycleId = request.collectionCycleId();
        if ((versionId == null) == (cycleId == null)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "document_version_id와 collection_cycle_id 중 하나만 보냅니다.");
        }
        String from = requireText("from_agent", request.fromAgent(), MAX_AGENT);
        String to = requireText("to_agent", request.toAgent(), MAX_AGENT);
        String text = requireText("message_text", request.messageText(), MAX_TEXT);
        String kind = request.messageKind() == null ? "" : request.messageKind().strip();
        if (!KIND.matcher(kind).matches()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "message_kind는 영문 대문자·숫자·밑줄입니다(예: REASON_SUBMITTED).");
        }
        String taskId = request.a2aTaskId() == null || request.a2aTaskId().isBlank() ? null : request.a2aTaskId().strip();
        if (taskId != null && taskId.length() > MAX_TASK_ID) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "a2a_task_id는 " + MAX_TASK_ID + "자까지입니다.");
        }
        boolean exists = versionId != null ? messages.versionExists(versionId) : messages.cycleExists(cycleId);
        if (!exists) {
            throw new BusinessException(ErrorCode.NOT_FOUND, versionId != null ? "문서 버전이 없습니다." : "수집 회차가 없습니다.");
        }
        if (request.agentProposalId() != null && !messages.proposalInThread(request.agentProposalId(), versionId, cycleId)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "agent_proposal_id가 이 버전·회차의 제안이 아닙니다.");
        }
        long id = messages.insert(new NewMessage(versionId, cycleId, request.agentProposalId(), from, to, kind, text,
                taskId, service));
        return messages.findById(id).map(AgentMessageDtos.Message::from).orElseThrow();
    }

    // ---- 읽기(사람) -------------------------------------------------------------

    /** 확인할 것이 있는 대화방을 먼저, 그다음 최근 순 */
    @Transactional(readOnly = true)
    public List<AgentMessageDtos.Thread> threads(long actorId) {
        AppUser actor = userQueryService.requireActiveUser(actorId);
        if (actor.getRole() == UserRole.UNASSIGNED) {
            return List.of();
        }
        return messages.findThreads(actorId, actor.isPlanner()).stream().map(AgentMessageDtos.Thread::from)
                .sorted(Comparator.comparing((AgentMessageDtos.Thread t) -> t.pendingCount() > 0 ? 0 : 1))
                .toList();
    }

    @Transactional(readOnly = true)
    public AgentMessageDtos.ThreadDetail thread(long actorId, String kind, long id) {
        AppUser actor = userQueryService.requireActiveUser(actorId);
        Long versionId = null;
        Long cycleId = null;
        switch (kind) {
            case "version" -> {
                versionAccessService.requireVersion(actorId, id);
                versionId = id;
            }
            case "cycle" -> {
                if (!actor.isPlanner() || !messages.cycleExists(id)) {
                    throw new BusinessException(ErrorCode.NOT_FOUND);
                }
                cycleId = id;
            }
            default -> throw new BusinessException(ErrorCode.NOT_FOUND);
        }
        AgentMessageDtos.Thread thread = messages.findThread(actorId, actor.isPlanner(), versionId, cycleId)
                .map(AgentMessageDtos.Thread::from)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND, "아직 Agent 대화가 없습니다."));
        List<AgentMessageDtos.Message> rows = messages.findByThread(versionId, cycleId).stream()
                .map(AgentMessageDtos.Message::from).toList();
        Long v = versionId;
        Long c = cycleId;
        List<AgentProposalResponse> decidable = proposals.findDecidable(actorId, null).stream()
                .filter(p -> v != null ? Objects.equals(p.documentVersionId(), v) : Objects.equals(p.collectionCycleId(), c))
                .map(AgentProposalResponse::from).toList();
        return new AgentMessageDtos.ThreadDetail(thread, rows, decidable);
    }

    private static String requireText(String field, String value, int max) {
        if (value == null || value.isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
        String stripped = value.strip();
        if (stripped.length() > max) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "는 " + max + "자까지입니다.");
        }
        return stripped;
    }
}
