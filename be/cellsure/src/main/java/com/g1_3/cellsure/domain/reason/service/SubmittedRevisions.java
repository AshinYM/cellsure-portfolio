package com.g1_3.cellsure.domain.reason.service;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.ReviewReason;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewReasonRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/** 검토 요청에 실을 소명 개정을 고르고 검사한다(ReviewRequestService의 트랜잭션 안에서 부른다). */
@Component
public class SubmittedRevisions {

    private final GapReasonRepository gapReasonRepository;
    private final ReasonRevisionRepository reasonRevisionRepository;
    private final ReasonGapRepository reasonGapRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ReviewReasonRepository reviewReasonRepository;
    private final ReviewStages reviewStages;

    public SubmittedRevisions(GapReasonRepository gapReasonRepository, ReasonRevisionRepository reasonRevisionRepository,
            ReasonGapRepository reasonGapRepository, ReviewEventRepository reviewEventRepository,
            ReviewReasonRepository reviewReasonRepository, ReviewStages reviewStages) {
        this.gapReasonRepository = gapReasonRepository;
        this.reasonRevisionRepository = reasonRevisionRepository;
        this.reasonGapRepository = reasonGapRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.reviewReasonRepository = reviewReasonRepository;
        this.reviewStages = reviewStages;
    }

    /** 최신 원문 개정만, 반려본 재요청이면 직전에 실었던 개정도 다시 싣고, 기준 초과 갭을 모두 소명해야 한다. */
    List<ReasonRevision> pick(DocumentVersion version, List<Long> revisionIds, boolean resubmit) {
        Set<Long> resendable = resubmit ? lastSubmittedRevisionIds(version) : Set.of();
        List<ReasonRevision> submitted = requireLatestOriginals(version, revisionIds, resendable);
        requireAllGapsExplained(version, submitted);
        return submitted;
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
}
