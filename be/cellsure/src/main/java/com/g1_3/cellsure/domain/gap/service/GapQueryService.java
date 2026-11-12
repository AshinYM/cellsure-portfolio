package com.g1_3.cellsure.domain.gap.service;

import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.dto.GapComparisonResponse;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.GapsResponse;
import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapCellRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 버전의 두 종류 갭·비교 기준·정책·확인 필요 칸 조회(API-GP-01). 조회 전용이다.
 * 역할·조직 열람 범위 필터는 인증 사용자 컨텍스트(CELL-131)가 들어오면 붙인다.
 */
@Service
@Transactional(readOnly = true)
public class GapQueryService {

    private final DocumentVersionRepository documentVersionRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final GapComparisonRepository gapComparisonRepository;
    private final GapCellRepository gapCellRepository;

    public GapQueryService(DocumentVersionRepository documentVersionRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, GapContextQueryRepository gapContextQueryRepository,
            GapComparisonRepository gapComparisonRepository, GapCellRepository gapCellRepository) {
        this.documentVersionRepository = documentVersionRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.gapComparisonRepository = gapComparisonRepository;
        this.gapCellRepository = gapCellRepository;
    }

    /** 가장 최근 성공한 수치 실행 기준이다. 아직 파싱 전이면 비교·갭·확인 필요 칸이 비어 있다. */
    public GapsResponse gaps(Long documentVersionId) {
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        GapPolicyResponse policy = version.getCycleTargetId() == null ? null
                : gapContextQueryRepository.findPolicyForCycleTarget(version.getCycleTargetId()).orElse(null);

        Long currentRun = parsedDataQueryRepository.findLatestSucceededParseRunId(documentVersionId).orElse(null);
        if (currentRun == null) {
            return new GapsResponse(DocumentVersionResponse.from(version), List.of(), List.of(), policy, List.of());
        }
        List<GapComparison> comparisons = gapComparisonRepository.findByCurrentParseRunIdOrderByIdAsc(currentRun);
        List<Long> comparisonIds = comparisons.stream().map(GapComparison::getId).toList();
        List<ParseIssueResponse> issues = gapContextQueryRepository.findIssues(currentRun);

        return new GapsResponse(
                DocumentVersionResponse.from(version),
                comparisons.stream().map(GapComparisonResponse::from).toList(),
                comparisonIds.isEmpty() ? List.of()
                        : gapCellRepository.findByGapComparisonIdInOrderByIdAsc(comparisonIds).stream()
                                .map(GapCellResponse::from).toList(),
                policy,
                issues);
    }
}
