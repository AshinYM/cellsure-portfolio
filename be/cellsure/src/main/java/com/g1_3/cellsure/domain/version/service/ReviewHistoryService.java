package com.g1_3.cellsure.domain.version.service;

import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewHistoryResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewReasonResponse;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewReasonRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 버전 판단 이력·당시 소명 참조(API-SY-04, FR-M3-16).
 * 역할·조직 열람 범위 필터는 인증 사용자 컨텍스트(CELL-131)가 들어오면 붙인다.
 */
@Service
@Transactional(readOnly = true)
public class ReviewHistoryService {

    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ReviewReasonRepository reviewReasonRepository;

    public ReviewHistoryService(DocumentVersionRepository documentVersionRepository,
            ReviewEventRepository reviewEventRepository, ReviewReasonRepository reviewReasonRepository) {
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.reviewReasonRepository = reviewReasonRepository;
    }

    public ReviewHistoryResponse history(Long documentVersionId) {
        if (!documentVersionRepository.existsById(documentVersionId)) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
        List<ReviewEvent> events = reviewEventRepository.findByDocumentVersionIdOrderByIdAsc(documentVersionId);
        List<Long> eventIds = events.stream().map(ReviewEvent::getId).toList();
        return new ReviewHistoryResponse(
                events.stream().map(ReviewEventResponse::from).toList(),
                eventIds.isEmpty() ? List.of()
                        : reviewReasonRepository.findByReviewEventIdInOrderByIdAsc(eventIds).stream()
                                .map(ReviewReasonResponse::from).toList());
    }
}
