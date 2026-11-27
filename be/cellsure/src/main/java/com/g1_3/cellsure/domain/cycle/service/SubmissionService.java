package com.g1_3.cellsure.domain.cycle.service;

import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;
import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapCellRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.notification.dto.NotificationResponse;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.repository.NotificationRepository;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository.VersionParseRun;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

/**
 * 제출 대상·소명 요청·반영본·알림 현황(API-SY-02, UI-09, FR-M3-17·20).
 * - 제출 대상(cycle_targets)마다 한 항목이다. 아직 올리지 않은 대상도 빈 목록으로 보여 준다(미제출은 파일 상태가 아님)
 * - 버전·판단 사건·알림은 대상에 귀속된 버전 전체, 소명·갭은 최신 버전(현재 제출본)만 싣는다
 * - workflow_status는 현재 제출본의 상태로 거른다. 상태 목록은 D-04 미결이라 지금 enum만 받는다.
 *   거르기는 쪽을 자른 뒤에 하므로 한 쪽이 page_size보다 짧을 수 있다
 */
@Service
@Transactional(readOnly = true)
public class SubmissionService {

    private final CycleQueryRepository cycleQueryRepository;
    private final VersionAccessService versionAccessService;
    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final GapReasonRepository gapReasonRepository;
    private final ReasonViewAssembler reasonViewAssembler;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapComparisonRepository gapComparisonRepository;
    private final GapCellRepository gapCellRepository;
    private final NotificationRepository notificationRepository;

    public SubmissionService(CycleQueryRepository cycleQueryRepository, VersionAccessService versionAccessService,
            LedgerRepository ledgerRepository, DocumentVersionRepository documentVersionRepository,
            ReviewEventRepository reviewEventRepository, GapReasonRepository gapReasonRepository,
            ReasonViewAssembler reasonViewAssembler, ParsedDataQueryRepository parsedDataQueryRepository,
            GapComparisonRepository gapComparisonRepository, GapCellRepository gapCellRepository,
            NotificationRepository notificationRepository) {
        this.cycleQueryRepository = cycleQueryRepository;
        this.versionAccessService = versionAccessService;
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.gapReasonRepository = gapReasonRepository;
        this.reasonViewAssembler = reasonViewAssembler;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapComparisonRepository = gapComparisonRepository;
        this.gapCellRepository = gapCellRepository;
        this.notificationRepository = notificationRepository;
    }

    public CursorPage<SubmissionResponse> list(long actorId, long collectionCycleId, Long organizationId,
            String workflowStatus, Long cursor, Integer pageSize) {
        CursorPage.fetchLimit(pageSize);
        WorkflowStatus status = parseStatus(workflowStatus);
        cycleQueryRepository.findCycle(collectionCycleId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        Set<Long> visible = versionAccessService.visibleOrganizationIds(actorId).orElse(null);
        if (organizationId != null && visible != null && !visible.contains(organizationId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "담당 조직의 제출 현황만 볼 수 있습니다.");
        }

        List<CycleTargetResponse> fetched = cycleQueryRepository.findTargets(collectionCycleId, visible, organizationId,
                cursor, pageSize == null ? null : pageSize + 1);
        CursorPage<CycleTargetResponse> targets = CursorPage.of(fetched, pageSize, CycleTargetResponse::cycleTargetId);
        return new CursorPage<>(assemble(targets.items(), status), targets.nextCursor());
    }

    /**
     * 대상마다 원장·버전·검토 사건·알림과 현재 버전의 소명·갭을 붙인다. 모두 대상 목록 단위로 한 번씩 조회한다.
     * 대상마다 따로 조회하면 회차의 대상 수만큼 SQL이 늘어난다.
     */
    private List<SubmissionResponse> assemble(List<CycleTargetResponse> targets, WorkflowStatus status) {
        if (targets.isEmpty()) {
            return List.of();
        }
        Map<Long, Ledger> ledgers = ledgerRepository.findAllById(targets.stream().map(CycleTargetResponse::ledgerId)
                .distinct().toList()).stream().collect(Collectors.toMap(Ledger::getId, Function.identity()));
        Map<Long, List<DocumentVersion>> versionsByTarget = documentVersionRepository
                .findByCycleTargetIdInOrderByVersionNoAsc(targets.stream().map(CycleTargetResponse::cycleTargetId)
                        .toList())
                .stream().collect(Collectors.groupingBy(DocumentVersion::getCycleTargetId));
        List<Long> versionIds = versionsByTarget.values().stream().flatMap(List::stream).map(DocumentVersion::getId)
                .toList();
        Map<Long, List<ReviewEvent>> events = versionIds.isEmpty() ? Map.of()
                : reviewEventRepository.findByDocumentVersionIdInOrderByIdAsc(versionIds).stream()
                        .collect(Collectors.groupingBy(ReviewEvent::getDocumentVersionId));
        Map<Long, List<Notification>> notifications = versionIds.isEmpty() ? Map.of()
                : notificationRepository.findByDocumentVersionIdInOrderByIdAsc(versionIds).stream()
                        .collect(Collectors.groupingBy(Notification::getDocumentVersionId));

        List<CycleTargetResponse> matched = targets.stream()
                .filter(target -> matches(versionsByTarget.getOrDefault(target.cycleTargetId(), List.of()), status))
                .toList();
        List<Long> currentIds = matched.stream()
                .map(target -> versionsByTarget.getOrDefault(target.cycleTargetId(), List.of()))
                .filter(versions -> !versions.isEmpty()).map(versions -> versions.getLast().getId()).toList();
        Related related = new Related(events, notifications, reasonsByVersion(currentIds), gapsByVersion(currentIds));
        return matched.stream()
                .map(target -> submission(target, ledgers.get(target.ledgerId()),
                        versionsByTarget.getOrDefault(target.cycleTargetId(), List.of()), related))
                .toList();
    }

    /** 대상 목록 단위로 한 번씩 읽은 버전별 연관 자료(검토 사건·알림은 모든 버전, 소명·갭은 현재 버전). */
    private record Related(Map<Long, List<ReviewEvent>> events, Map<Long, List<Notification>> notifications,
            Map<Long, List<ReasonView>> reasons, Map<Long, List<GapCellResponse>> gaps) {
    }

    private SubmissionResponse submission(CycleTargetResponse target, Ledger ledger, List<DocumentVersion> versions,
            Related related) {
        Map<Long, List<ReviewEvent>> events = related.events();
        Map<Long, List<Notification>> notifications = related.notifications();
        Map<Long, List<ReasonView>> reasons = related.reasons();
        Map<Long, List<GapCellResponse>> gaps = related.gaps();
        DocumentVersion current = versions.isEmpty() ? null : versions.getLast();
        return new SubmissionResponse(
                target,
                ledger == null ? null : LedgerResponse.from(ledger),
                versions.stream().map(DocumentVersionResponse::from).toList(),
                versions.stream().flatMap(v -> events.getOrDefault(v.getId(), List.of()).stream())
                        .map(ReviewEventResponse::from).toList(),
                current == null ? List.of() : reasons.getOrDefault(current.getId(), List.of()),
                current == null ? List.of() : gaps.getOrDefault(current.getId(), List.of()),
                versions.stream().flatMap(v -> notifications.getOrDefault(v.getId(), List.of()).stream())
                        .map(NotificationResponse::from).toList());
    }

    /** 현재 버전별 소명(오래된 것부터). */
    private Map<Long, List<ReasonView>> reasonsByVersion(List<Long> documentVersionIds) {
        if (documentVersionIds.isEmpty()) {
            return Map.of();
        }
        return reasonViewAssembler.views(gapReasonRepository.findByDocumentVersionIdInOrderByIdAsc(documentVersionIds))
                .stream().collect(Collectors.groupingBy(view -> view.reason().documentVersionId()));
    }

    /** 현재 버전별로 가장 최근 성공 실행의 갭. 아직 파싱 전인 버전은 빠진다. */
    private Map<Long, List<GapCellResponse>> gapsByVersion(List<Long> documentVersionIds) {
        if (documentVersionIds.isEmpty()) {
            return Map.of();
        }
        Map<Long, Long> versionByRun = parsedDataQueryRepository.findLatestSucceededParseRunIds(documentVersionIds)
                .stream().collect(Collectors.toMap(VersionParseRun::parseRunId, VersionParseRun::documentVersionId));
        if (versionByRun.isEmpty()) {
            return Map.of();
        }
        Map<Long, Long> versionByComparison = gapComparisonRepository
                .findByCurrentParseRunIdInOrderByIdAsc(versionByRun.keySet()).stream()
                .collect(Collectors.toMap(GapComparison::getId, c -> versionByRun.get(c.getCurrentParseRunId())));
        if (versionByComparison.isEmpty()) {
            return Map.of();
        }
        return gapCellRepository.findByGapComparisonIdInOrderByIdAsc(versionByComparison.keySet()).stream()
                .collect(Collectors.groupingBy(cell -> versionByComparison.get(cell.getGapComparisonId()),
                        Collectors.mapping(GapCellResponse::from, Collectors.toList())));
    }

    private static boolean matches(List<DocumentVersion> versions, WorkflowStatus status) {
        return status == null || (!versions.isEmpty() && versions.getLast().getWorkflowStatus() == status);
    }

    private static WorkflowStatus parseStatus(String value) {
        if (value == null) {
            return null;
        }
        return Arrays.stream(WorkflowStatus.values()).filter(s -> s.name().equals(value)).findFirst()
                .orElseThrow(() -> new BusinessException(ErrorCode.INVALID_REQUEST,
                        "workflow_status는 " + Arrays.toString(WorkflowStatus.values()) + " 중 하나입니다."));
    }
}
