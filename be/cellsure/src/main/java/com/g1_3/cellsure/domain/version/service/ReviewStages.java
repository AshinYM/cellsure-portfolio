package com.g1_3.cellsure.domain.version.service;

import java.util.List;
import java.util.Optional;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;

/**
 * 첨부1 검토 대기 버전의 제출 상태(FR-M3-17~20, 기획서 M3-13·14, CELL-157). 버전 상태값은 늘리지 않고 판단만 한다.
 * - 소명 전: 회차가 있는 버전이 검토 요청 전이고 기준 초과 갭이 1건 이상
 * - 검토 큐: 검토 요청을 했거나, 기준 초과 갭이 0건이거나, 회차 없는 연초 기준선
 * - 갭 계산 전: 갭 계산이 끝나지 않았거나 실패했다. 0건으로 보지 않는다
 * 소명 작성·검토 요청·승인·반려가 모두 이 판단을 쓴다. 호출하는 쪽이 검토 대기·첨부1인지 먼저 확인한다.
 * 반려본은 SUBMIT 사건이 있어 검토 큐로 나오므로, 소명 수정·검토 재요청 여부는 isResubmittable로 따로 판단한다(CELL-177).
 */
@Component
public class ReviewStages {

    public enum Stage {
        REASON_PENDING, IN_QUEUE, GAPS_NOT_READY
    }

    private final ReviewEventRepository reviewEventRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final DocumentVersionRepository documentVersionRepository;

    public ReviewStages(ReviewEventRepository reviewEventRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, DocumentVersionRepository documentVersionRepository) {
        this.reviewEventRepository = reviewEventRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.documentVersionRepository = documentVersionRepository;
    }

    public Stage stageOf(DocumentVersion version) {
        if (version.getCycleTargetId() == null
                || reviewEventRepository.existsByDocumentVersionIdAndAction(version.getId(), ReviewAction.SUBMIT)) {
            return Stage.IN_QUEUE;
        }
        Optional<Long> run = parsedDataQueryRepository.findLatestSucceededParseRunId(version.getId());
        if (run.isEmpty() || !parsedDataQueryRepository.hasGapComparison(run.get())) {
            return Stage.GAPS_NOT_READY;
        }
        return parsedDataQueryRepository.findExceedingGapCellIds(run.get()).isEmpty()
                ? Stage.IN_QUEUE
                : Stage.REASON_PENDING;
    }

    /**
     * 소명을 고쳐 같은 버전으로 검토를 다시 요청할 수 있는 최신 반려본(기획서 M3-13·14, FN-RS-02·FN-RV-03).
     * 같은 제출 대상에 더 새 버전이 없는 반려본이다. 회차 없는 기준선과 기준 초과 갭이 0건인 반려본은
     * 소명할 갭이 없어 새 버전 업로드로만 다시 낸다(11/25 PM 결정).
     */
    public boolean isResubmittable(DocumentVersion version) {
        return version.getWorkflowStatus() == WorkflowStatus.REJECTED
                && version.getCycleTargetId() != null
                && !documentVersionRepository.existsByCycleTargetIdAndVersionNoGreaterThan(version.getCycleTargetId(),
                        version.getVersionNo())
                && !exceedingGapCellIds(version).isEmpty();
    }

    /** 검토 요청이 모두 소명해야 하는 기준 초과 갭(계획 대비·추정 변경). */
    public List<Long> exceedingGapCellIds(DocumentVersion version) {
        return parsedDataQueryRepository.findLatestSucceededParseRunId(version.getId())
                .map(parsedDataQueryRepository::findExceedingGapCellIds)
                .orElse(List.of());
    }
}
