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
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.ReviewReason;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewReasonRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 소명 제출·검토 요청(API-RS-04, FR-M3-03·17·20).
 * - 제출 상태가 소명 전인 버전과 제출 대상의 최신 반려본에만 한다(ReviewStages). 검토 큐·대체됨·승인 버전,
 *   최신이 아닌 반려본은 CONFLICT다
 * - 버전 상태는 검토 대기를 유지하고 SUBMIT 사건과 참고 소명 개정만 남긴다. 이 사건이 생기면 검토 큐 대상이다
 * - 반려본 재요청은 같은 버전을 반려에서 검토 대기로 되돌려 다시 검토 큐에 넣는다(CELL-177, FN-RV-03)
 * - 소명마다 최신 원문 개정만 싣는다. 낡은 원문을 실으면 CONFLICT다. 이미 낸 개정은 반려본 재요청에서
 *   직전 검토 요청에 실었던 것(고치지 않은 소명)만 다시 실을 수 있다
 * - 실은 개정이 모든 기준 초과 갭을 소명하지 않으면 REASON_INCOMPLETE와 누락 갭 ID를 돌려준다(FR-M3-19)
 */
@Service
public class ReviewRequestService {

    static final String FULL_REVIEW = "FULL_REVIEW";
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_REVIEW_REQUESTED = "REVIEW_REQUESTED";
    static final String AUDIT_TARGET_TYPE = "DOCUMENT_VERSION";

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;
    private final GapReasonRepository gapReasonRepository;
    private final ReasonRevisionRepository reasonRevisionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ReviewReasonRepository reviewReasonRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final UserQueryService userQueryService;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AuditEventRepository auditEventRepository;
    private final ReasonGapRepository reasonGapRepository;
    private final ReviewStages reviewStages;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public ReviewRequestService(DocumentVersionRepository documentVersionRepository,
            LedgerRepository ledgerRepository, GapReasonRepository gapReasonRepository,
            ReasonRevisionRepository reasonRevisionRepository, ReviewEventRepository reviewEventRepository,
            ReviewReasonRepository reviewReasonRepository, ParsedDataQueryRepository parsedDataQueryRepository,
            UserQueryService userQueryService, OrganizationMemberRepository organizationMemberRepository,
            AuditEventRepository auditEventRepository, ReasonGapRepository reasonGapRepository,
            ReviewStages reviewStages, Clock clock, CycleLockGuard cycleLockGuard) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
        this.gapReasonRepository = gapReasonRepository;
        this.reasonRevisionRepository = reasonRevisionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.reviewReasonRepository = reviewReasonRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.userQueryService = userQueryService;
        this.organizationMemberRepository = organizationMemberRepository;
        this.auditEventRepository = auditEventRepository;
        this.reasonGapRepository = reasonGapRepository;
        this.reviewStages = reviewStages;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    @Transactional
    public ReviewDecisionResponse submit(Long documentVersionId, long actorId, ReviewSubmitRequest request) {
        cycleLockGuard.requireOpenForVersion(documentVersionId);
        List<Long> revisionIds = validate(request);
        Ledger ledger = lockLedgerOf(documentVersionId);
        // 잠근 뒤에 읽어야 동시에 들어온 업로드의 대체 처리가 반영된 상태를 본다.
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledger.getId()))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "검토 요청은 첨부1에만 합니다.");
        }
        userQueryService.requireActiveUser(actorId);
        if (!isMember(actorId, ledger)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "제출 조직 담당자만 검토를 요청할 수 있습니다.");
        }
        RowVersions.verify(request.documentVersionRowVersion(), version.getRowVersion());
        boolean resubmit = reviewStages.isResubmittable(version);
        if (!resubmit) {
            requireReasonPending(version);
        }
        Set<Long> resendable = resubmit ? lastSubmittedRevisionIds(version) : Set.of();
        List<ReasonRevision> submitted = requireLatestOriginals(version, revisionIds, resendable);
        requireAllGapsExplained(version, submitted);

        OffsetDateTime now = OffsetDateTime.now(clock);
        Long parseRunId = parsedDataQueryRepository.findLatestSucceededParseRunId(version.getId()).orElse(null);
        ReviewEvent event = reviewEventRepository.save(version.submit(parseRunId, actorId, now));
        submitted.stream()
                .filter(revision -> !revision.isSubmitted())
                .forEach(revision -> revision.markSubmitted(now));
        reviewReasonRepository.saveAll(submitted.stream()
                .map(revision -> ReviewReason.of(event.getId(), revision.getGapReasonId(), revision.getId(), null))
                .toList());
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_REVIEW_REQUESTED, AUDIT_TARGET_TYPE,
                String.valueOf(version.getId()), now));
        // 응답에 올라간 row_version을 내보내려고 먼저 반영한다.
        documentVersionRepository.flush();
        return new ReviewDecisionResponse(ReviewEventResponse.from(event), DocumentVersionResponse.from(version),
                LedgerResponse.from(ledger));
    }

    private void requireReasonPending(DocumentVersion version) {
        if (!version.isPendingReview()) {
            throw new BusinessException(ErrorCode.CONFLICT, "검토 대기 중인 버전만 검토를 요청할 수 있습니다.");
        }
        if (reviewStages.stageOf(version) != Stage.REASON_PENDING) {
            throw new BusinessException(ErrorCode.CONFLICT, "소명 전인 버전만 검토를 요청할 수 있습니다.");
        }
    }

    /** 반려 직전 검토 요청(마지막 SUBMIT)에 실은 원문 개정 */
    private Set<Long> lastSubmittedRevisionIds(DocumentVersion version) {
        List<ReviewEvent> submits = reviewEventRepository.findByDocumentVersionIdOrderByIdAsc(version.getId()).stream()
                .filter(event -> event.getAction() == ReviewAction.SUBMIT)
                .toList();
        if (submits.isEmpty()) {
            return Set.of();
        }
        return reviewReasonRepository.findByReviewEventIdInOrderByIdAsc(List.of(submits.getLast().getId())).stream()
                .map(ReviewReason::getOriginalReasonRevisionId)
                .collect(Collectors.toUnmodifiableSet());
    }

    private static List<Long> validate(ReviewSubmitRequest request) {
        List<Long> ids = request.reasonRevisionIds();
        if (ids == null || request.documentVersionRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "reason_revision_ids와 document_version_row_version은 필수입니다.");
        }
        if (ids.stream().anyMatch(Objects::isNull) || new HashSet<>(ids).size() != ids.size()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "소명 개정 ID가 비었거나 중복되었습니다.");
        }
        return List.copyOf(ids);
    }

    private void requireAllGapsExplained(DocumentVersion version, List<ReasonRevision> submitted) {
        List<Long> revisionIds = submitted.stream().map(ReasonRevision::getId).toList();
        Set<Long> explained = revisionIds.isEmpty() ? Set.of()
                : reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(revisionIds).stream()
                        .map(ReasonGap::getGapCellId)
                        .collect(Collectors.toSet());
        List<ErrorDetail> missing = reviewStages.exceedingGapCellIds(version).stream()
                .filter(id -> !explained.contains(id))
                .<ErrorDetail>map(ErrorDetail.MissingReason::new)
                .toList();
        if (!missing.isEmpty()) {
            throw new BusinessException(ErrorCode.REASON_INCOMPLETE,
                    "기준 초과 갭 " + missing.size() + "건의 소명이 누락되었습니다.", missing);
        }
    }

    private List<ReasonRevision> requireLatestOriginals(DocumentVersion version, List<Long> revisionIds,
            Set<Long> resendable) {
        List<Long> reasonIds = gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(version.getId()).stream()
                .map(GapReason::getId)
                .toList();
        List<ReasonRevision> all = reasonIds.isEmpty() ? List.of()
                : reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(reasonIds);
        Map<Long, ReasonRevision> byId = all.stream()
                .collect(Collectors.toMap(ReasonRevision::getId, Function.identity()));
        List<ReasonRevision> picked = revisionIds.stream()
                .map(id -> {
                    ReasonRevision revision = byId.get(id);
                    if (revision == null || !revision.isOriginal()) {
                        throw new BusinessException(ErrorCode.INVALID_REQUEST, "이 버전 소명의 원문 개정이 아닙니다: " + id);
                    }
                    return revision;
                })
                .toList();
        if (picked.stream().map(ReasonRevision::getGapReasonId).distinct().count() != picked.size()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "소명 하나에 개정 하나만 실을 수 있습니다.");
        }
        for (ReasonRevision revision : picked) {
            boolean newer = all.stream().anyMatch(other -> other.isOriginal()
                    && other.getGapReasonId().equals(revision.getGapReasonId())
                    && other.getRevisionNo() > revision.getRevisionNo());
            if (newer) {
                throw new BusinessException(ErrorCode.CONFLICT, "더 새 원문 개정이 있습니다. 최신 소명을 다시 불러와 주세요.");
            }
            if (revision.isSubmitted() && !resendable.contains(revision.getId())) {
                throw new BusinessException(ErrorCode.CONFLICT, "이미 제출한 소명 개정입니다: " + revision.getId());
            }
        }
        return picked;
    }

    private Ledger lockLedgerOf(Long documentVersionId) {
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return ledgerRepository.findByIdForUpdate(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }

    private boolean isMember(long actorId, Ledger ledger) {
        return organizationMemberRepository.findByAppUserIdAndActiveTrue(actorId).stream()
                .anyMatch(member -> member.getOrganizationId().equals(ledger.getOrganizationId()));
    }
}
