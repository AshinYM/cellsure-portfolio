package com.g1_3.cellsure.domain.version.service;

import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.DifferenceResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 임의 두 버전 일반 비교(API-VE-05, FR-M2-15). 각 버전의 가장 최근 성공 파싱 결과를 비교한다.
 * 업로드 때 고정한 비교 기준·현재 반영본·Ping에는 영향을 주지 않는 조회 전용이다.
 * 역할·조직 열람 범위 필터는 양쪽 버전 모두에 인증 사용자 컨텍스트(CELL-131)가 들어오면 붙인다.
 */
@Service
@Transactional(readOnly = true)
public class VersionComparisonService {

    private final DocumentVersionRepository documentVersionRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;

    public VersionComparisonService(DocumentVersionRepository documentVersionRepository,
            ParsedDataQueryRepository parsedDataQueryRepository) {
        this.documentVersionRepository = documentVersionRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
    }

    /**
     * 커서는 정렬된 차이 목록의 위치다. 파싱 결과는 불변이라 같은 요청이면 순서가 바뀌지 않는다.
     * page_size를 생략하면 기본 건수가 미결(D-24)이라 전체를 돌려준다.
     */
    public Page<DifferenceResponse> compare(Long leftVersionId, Long rightVersionId, String accountKey,
            String periodMonth, String cursor, Integer pageSize) {
        Paging.requireValidPageSize(pageSize);
        YearMonth month = parseMonth(periodMonth);
        int offset = parseOffset(cursor);

        List<DifferenceResponse> differences = VersionComparator.compare(
                parsedDataQueryRepository.findCells(latestParseRun(leftVersionId), accountKey, month),
                parsedDataQueryRepository.findCells(latestParseRun(rightVersionId), accountKey, month));

        if (pageSize == null || offset + pageSize >= differences.size()) {
            return new Page<>(differences.subList(Math.min(offset, differences.size()), differences.size()), null);
        }
        return new Page<>(differences.subList(offset, offset + pageSize), String.valueOf(offset + pageSize));
    }

    private Long latestParseRun(Long documentVersionId) {
        if (!documentVersionRepository.existsById(documentVersionId)) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
        return parsedDataQueryRepository.findLatestSucceededParseRunId(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.PROCESSING_FAILED,
                        "버전 " + documentVersionId + "에 성공한 파싱 결과가 없습니다."));
    }

    private static YearMonth parseMonth(String periodMonth) {
        if (periodMonth == null) {
            return null;
        }
        try {
            return YearMonth.parse(periodMonth);
        } catch (DateTimeParseException e) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "period_month는 YYYY-MM 형식이어야 합니다.");
        }
    }

    private static int parseOffset(String cursor) {
        if (cursor == null) {
            return 0;
        }
        try {
            int offset = Integer.parseInt(cursor);
            if (offset < 0) {
                throw new NumberFormatException();
            }
            return offset;
        } catch (NumberFormatException e) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "cursor가 올바르지 않습니다.");
        }
    }
}
