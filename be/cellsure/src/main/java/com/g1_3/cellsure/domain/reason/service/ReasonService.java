package com.g1_3.cellsure.domain.reason.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.reason.dto.PlanningRevisionRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonCellQueryRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 갭 셀을 묶은 소명 저장과 조회(WBS 4.7.3, FR-M3-05·07·08, API-RS-01·02·03),
 * 경영기획의 소명 정리본(WBS 4.7.4, FR-M3-11, API-RV-01).
 * - 조직 소명은 제출 상태가 소명 전일 때만 쓰고 고친다. 검토 요청 뒤에는 고칠 수 없다(FR-M3-18, ReviewStages)
 * - 제출 대상의 최신 반려본도 소명을 새로 쓰고 고칠 수 있다(CELL-177, FN-RS-01·02, 11/25 PM 결정).
 *   소명할 갭이 없는 반려본(기준 초과 갭 0건·연초 기준선)은 새 버전 업로드로만 다시 낸다
 * - 정리본은 검토 큐에 들어간 버전에만 쓴다
 * - 이 버전의 기준을 넘은 갭 셀만 연결한다. 시스템은 묶음을 제안하지 않는다(FR-M3-07)
 * - 갭이 아닌 셀 연결과 한 셀 다중 소명은 D-17 미결이라 DECISION_REQUIRED로 거부한다
 * - 내용을 고치면 원문을 덮어쓰지 않고 새 개정과 새 셀 연결을 추가한다
 * - 정리본은 원문 개정을 가리키는 별도 개정이다. 원문과 원문의 셀 연결은 그대로 남는다
 */
@Service
public class ReasonService {

    static final String FULL_REVIEW = "FULL_REVIEW";
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_CREATED = "GAP_REASON_CREATED";
    static final String AUDIT_REVISED = "GAP_REASON_REVISED";
    static final String AUDIT_PLANNING_REVISED = "GAP_REASON_PLANNING_REVISED";
    static final String AUDIT_TARGET_TYPE = "GAP_REASON";
    /** 소명·정리본 최대 글자 수(FR-M3-11, OpenAPI maxLength). 이모지도 한 글자로 센다. */
    static final int MAX_CONTENT_LENGTH = 2000;

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;
    private final GapReasonRepository gapReasonRepository;
    private final ReasonRevisionRepository reasonRevisionRepository;
    private final ReasonGapRepository reasonGapRepository;
    private final ReasonCellQueryRepository reasonCellQueryRepository;
    private final ReasonViewAssembler reasonViewAssembler;
    private final UserQueryService userQueryService;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AuditEventRepository auditEventRepository;
    private final ReviewStages reviewStages;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public ReasonService(DocumentVersionRepository documentVersionRepository, LedgerRepository ledgerRepository,
            GapReasonRepository gapReasonRepository, ReasonRevisionRepository reasonRevisionRepository,
            ReasonGapRepository reasonGapRepository, ReasonCellQueryRepository reasonCellQueryRepository,
            ReasonViewAssembler reasonViewAssembler, UserQueryService userQueryService,
            OrganizationMemberRepository organizationMemberRepository, AuditEventRepository auditEventRepository,
            ReviewStages reviewStages, Clock clock, CycleLockGuard cycleLockGuard) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
        this.gapReasonRepository = gapReasonRepository;
        this.reasonRevisionRepository = reasonRevisionRepository;
        this.reasonGapRepository = reasonGapRepository;
        this.reasonCellQueryRepository = reasonCellQueryRepository;
        this.reasonViewAssembler = reasonViewAssembler;
        this.userQueryService = userQueryService;
        this.organizationMemberRepository = organizationMemberRepository;
        this.auditEventRepository = auditEventRepository;
        this.reviewStages = reviewStages;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    /** API-RS-01. 조직 담당자는 자기 조직, 경영기획은 전체를 본다. */
    @Transactional(readOnly = true)
    public List<ReasonView> list(Long documentVersionId, long actorId) {
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        Ledger ledger = ledgerRepository.findById(version.getLedgerId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        AppUser actor = userQueryService.requireActiveUser(actorId);
        if (!actor.isPlanner() && !isMember(actorId, ledger)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "담당 조직의 소명만 볼 수 있습니다.");
        }
        return reasonViewAssembler.views(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(documentVersionId));
    }

    /** API-RS-02 */
    @Transactional
    public ReasonView create(Long documentVersionId, long actorId, ReasonRequest request) {
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        validate(request);
        DocumentVersion version = lockAndRequireWritable(documentVersionId, actorId);
        List<GapReason> others = gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(documentVersionId);
        requireLinkable(version, request.gapCellIds(), others);

        OffsetDateTime now = OffsetDateTime.now(clock);
        GapReason reason = gapReasonRepository.save(GapReason.create(documentVersionId, actorId, now));
        saveRevision(reason, 1, actorId, request, now);
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_CREATED, AUDIT_TARGET_TYPE,
                String.valueOf(reason.getId()), now));
        return reasonViewAssembler.views(List.of(reason)).getFirst();
    }

    /** API-RS-03. 개정 번호는 정리본을 포함한 묶음 안에서 이어진다. */
    @Transactional
    public ReasonView revise(Long gapReasonId, long actorId, ReasonRequest request) {
        cycleLockGuard.requireOpenForReason(gapReasonId);
        validate(request);
        GapReason reason = gapReasonRepository.findById(gapReasonId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        DocumentVersion version = lockAndRequireWritable(reason.getDocumentVersionId(), actorId);
        List<GapReason> others = gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(version.getId()).stream()
                .filter(other -> !other.getId().equals(gapReasonId))
                .toList();
        requireLinkable(version, request.gapCellIds(), others);

        OffsetDateTime now = OffsetDateTime.now(clock);
        saveRevision(reason, nextRevisionNo(revisionsOf(gapReasonId)), actorId, request, now);
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_REVISED, AUDIT_TARGET_TYPE,
                String.valueOf(reason.getId()), now));
        return reasonViewAssembler.views(List.of(reason)).getFirst();
    }

    /**
     * API-RV-01. 화면이 불러온 원문 개정이 지금도 최신 원문이어야 한다. 그 사이 담당자가 원문을 고쳤으면
     * 낡은 원문을 정리한 것이므로 CONFLICT로 거부한다.
     */
    @Transactional
    public ReasonView addPlanningRevision(Long gapReasonId, long actorId, PlanningRevisionRequest request) {
        cycleLockGuard.requireOpenForReason(gapReasonId);
        if (request.basedOnReasonRevisionId() == null || request.reasonRevisionContent() == null
                || request.reasonRevisionContent().isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "based_on_reason_revision_id와 정리본 내용은 필수입니다.");
        }
        requireWithinLength(request.reasonRevisionContent());
        userQueryService.requirePlanner(actorId);
        GapReason reason = gapReasonRepository.findById(gapReasonId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        DocumentVersion version = lockFullReview(reason.getDocumentVersionId()).version();
        requirePendingReview(version);
        if (reviewStages.stageOf(version) != Stage.IN_QUEUE) {
            throw new BusinessException(ErrorCode.CONFLICT, "검토 요청을 받은 버전에만 소명 정리본을 쓸 수 있습니다.");
        }
        if (version.getAppUserId().equals(actorId)) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "자기가 올린 파일의 소명 정리는 정해지지 않았습니다(D-20).");
        }

        List<ReasonRevision> revisions = revisionsOf(gapReasonId);
        ReasonRevision basedOn = revisions.stream()
                .filter(revision -> revision.isOriginal() && revision.getId().equals(request.basedOnReasonRevisionId()))
                .findFirst()
                .orElseThrow(() -> new BusinessException(ErrorCode.INVALID_REQUEST, "이 소명의 원문 개정이 아닙니다."));
        boolean newerOriginal = revisions.stream()
                .anyMatch(revision -> revision.isOriginal() && revision.getRevisionNo() > basedOn.getRevisionNo());
        if (newerOriginal) {
            throw new BusinessException(ErrorCode.CONFLICT, "담당자가 원문을 새로 고쳤습니다. 최신 원문을 다시 불러와 주세요.");
        }

        OffsetDateTime now = OffsetDateTime.now(clock);
        reasonRevisionRepository.save(ReasonRevision.planning(gapReasonId, nextRevisionNo(revisions), basedOn.getId(),
                request.reasonRevisionContent(), actorId, now));
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_PLANNING_REVISED, AUDIT_TARGET_TYPE,
                String.valueOf(gapReasonId), now));
        return reasonViewAssembler.views(List.of(reason)).getFirst();
    }

    private List<ReasonRevision> revisionsOf(Long gapReasonId) {
        return reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(List.of(gapReasonId));
    }

    private static int nextRevisionNo(List<ReasonRevision> revisions) {
        return revisions.stream().mapToInt(ReasonRevision::getRevisionNo).max().orElse(0) + 1;
    }

    private void saveRevision(GapReason reason, int revisionNo, long actorId, ReasonRequest request,
            OffsetDateTime now) {
        ReasonRevision revision = reasonRevisionRepository.save(ReasonRevision.original(reason.getId(), revisionNo,
                request.reasonRevisionContent(), actorId, now));
        reasonGapRepository.saveAll(request.gapCellIds().stream()
                .map(gapCellId -> ReasonGap.of(revision.getId(), gapCellId))
                .toList());
    }

    private static void requireWithinLength(String content) {
        if (content.codePointCount(0, content.length()) > MAX_CONTENT_LENGTH) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "소명은 " + MAX_CONTENT_LENGTH + "자까지 쓸 수 있습니다.");
        }
    }

    private static void validate(ReasonRequest request) {
        if (request.reasonRevisionContent() == null || request.reasonRevisionContent().isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "소명 내용을 입력해야 합니다.");
        }
        requireWithinLength(request.reasonRevisionContent());
        List<Long> ids = request.gapCellIds();
        if (ids == null || ids.isEmpty() || ids.stream().anyMatch(Objects::isNull)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "소명에 연결할 갭 셀을 골라야 합니다.");
        }
        if (new HashSet<>(ids).size() != ids.size()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "같은 갭 셀을 두 번 연결할 수 없습니다.");
        }
    }

    /** 소명 전 버전과 제출 대상의 최신 반려본(CELL-177)에만 소명을 쓴다. */
    private DocumentVersion lockAndRequireWritable(Long documentVersionId, long actorId) {
        Locked locked = lockFullReview(documentVersionId);
        DocumentVersion version = locked.version();
        if (reviewStages.isResubmittable(version)) {
            requireMember(actorId, locked.ledger());
            return version;
        }
        requirePendingReview(version);
        requireMember(actorId, locked.ledger());
        if (reviewStages.stageOf(version) != Stage.REASON_PENDING) {
            throw new BusinessException(ErrorCode.CONFLICT, "소명 전인 버전에만 소명을 쓸 수 있습니다. 검토 요청 뒤에는 고칠 수 없습니다.");
        }
        return version;
    }

    // 경영기획이 직접 올린 파일의 소명 작성자는 D-20 미결이라 조직 담당자만 허용한다.
    private void requireMember(long actorId, Ledger ledger) {
        userQueryService.requireActiveUser(actorId);
        if (!isMember(actorId, ledger)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "제출 조직 담당자만 소명을 쓸 수 있습니다.");
        }
    }

    private static void requirePendingReview(DocumentVersion version) {
        if (!version.isPendingReview()) {
            throw new BusinessException(ErrorCode.CONFLICT, "검토 대기 중인 버전에만 소명을 쓸 수 있습니다.");
        }
    }

    /** 같은 원장의 업로드(대체됨 처리)·승인과 순서를 맞추려고 원장을 잠근 뒤 버전을 읽고 첨부1인지 확인한다. */
    private Locked lockFullReview(Long documentVersionId) {
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        Ledger ledger = ledgerRepository.findByIdForUpdate(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        // 잠근 뒤에 읽어야 동시에 들어온 업로드의 대체 처리가 반영된 상태를 본다.
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledger.getId()))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "소명은 첨부1에만 씁니다.");
        }
        return new Locked(ledger, version);
    }

    private record Locked(Ledger ledger, DocumentVersion version) {
    }

    private void requireLinkable(DocumentVersion version, List<Long> gapCellIds, List<GapReason> otherReasons) {
        Map<Long, ReasonCell> cells = reasonCellQueryRepository.findCells(gapCellIds).stream()
                .collect(Collectors.toMap(ReasonCell::gapCellId, Function.identity()));
        for (Long id : gapCellIds) {
            ReasonCell cell = cells.get(id);
            if (cell == null || !cell.documentVersionId().equals(version.getId())) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전의 갭 셀이 아닙니다: " + id);
            }
            if (!cell.exceedsThreshold()) {
                throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                        "기준을 넘지 않은 셀의 소명 연결은 정해지지 않았습니다(D-17): " + id);
            }
        }
        Set<Long> taken = reasonViewAssembler.linkedCellIds(otherReasons);
        for (Long id : gapCellIds) {
            if (taken.contains(id)) {
                throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                        "다른 소명에 연결된 셀입니다. 한 셀 다중 소명은 정해지지 않았습니다(D-17): " + id);
            }
        }
    }

    private boolean isMember(long actorId, Ledger ledger) {
        return organizationMemberRepository.findByAppUserIdAndActiveTrue(actorId).stream()
                .anyMatch(member -> member.getOrganizationId().equals(ledger.getOrganizationId()));
    }
}
