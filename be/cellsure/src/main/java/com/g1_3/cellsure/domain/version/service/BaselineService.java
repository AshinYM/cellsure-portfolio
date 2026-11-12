package com.g1_3.cellsure.domain.version.service;

import java.util.List;

import org.springframework.data.domain.Limit;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.BaselineResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장 승인 버전 목록(API-VE-03)과 기준 버전 조회(API-VE-04). 승인한 버전만 기준 버전이 된다(FR-M2-06).
 * 역할·조직 열람 범위 필터는 인증 사용자 컨텍스트(CELL-131)가 들어오면 붙인다.
 */
@Service
@Transactional(readOnly = true)
public class BaselineService {

    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;

    public BaselineService(LedgerRepository ledgerRepository, DocumentVersionRepository documentVersionRepository,
            ReviewEventRepository reviewEventRepository, ParsedDataQueryRepository parsedDataQueryRepository) {
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
    }

    /**
     * 승인 사건 최신순. 철회된 승인도 이력이라 함께 나온다(표시 방식은 D-03 미결).
     * page_size를 생략하면 기본 건수가 미결(D-24)이라 전체를 돌려준다.
     */
    public Page<ReviewEventResponse> approvals(Long ledgerId, Long cursor, Integer pageSize) {
        requireLedger(ledgerId);
        Paging.requireValidPageSize(pageSize);
        Limit limit = pageSize == null ? Limit.unlimited() : Limit.of(pageSize + 1);
        List<ReviewEvent> rows = reviewEventRepository.findLedgerEvents(ledgerId, ReviewAction.APPROVE, cursor,
                limit);
        boolean hasNext = pageSize != null && rows.size() > pageSize;
        List<ReviewEvent> page = hasNext ? rows.subList(0, pageSize) : rows;
        return new Page<>(page.stream().map(ReviewEventResponse::from).toList(),
                hasNext ? String.valueOf(page.getLast().getId()) : null);
    }

    /**
     * 기본은 원장이 현재 반영 중인 승인이다. "가장 최근"의 정의(D-12)가 정해지면 다시 본다.
     * 시점 지정(as_of)은 의미가 D-14 미결이라 DECISION_REQUIRED로 거부한다.
     */
    public BaselineResponse baseline(Long ledgerId, Long reviewEventId, String asOf) {
        if (asOf != null) {
            if (reviewEventId != null) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST,
                        "review_event_id와 as_of는 함께 지정할 수 없습니다.");
            }
            throw new BusinessException(ErrorCode.DECISION_REQUIRED, "시점 지정 조회는 의미가 정해지지 않았습니다(D-14).");
        }
        Ledger ledger = requireLedger(ledgerId);
        Long eventId = reviewEventId != null ? reviewEventId : ledger.getCurrentReviewEventId();
        if (eventId == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "이 원장에는 아직 승인된 버전이 없습니다.");
        }

        ReviewEvent event = reviewEventRepository.findById(eventId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        DocumentVersion version = documentVersionRepository.findById(event.getDocumentVersionId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        // 다른 원장의 사건이나 승인이 아닌 사건은 이 원장의 기준 버전이 아니다.
        if (event.getAction() != ReviewAction.APPROVE || !version.getLedgerId().equals(ledgerId)) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "이 원장의 승인 사건이 아닙니다.");
        }
        ParseRunResponse parseRun = event.getParseRunId() == null ? null
                : parsedDataQueryRepository.findParseRun(event.getParseRunId()).orElse(null);

        return new BaselineResponse(LedgerResponse.from(ledger), ReviewEventResponse.from(event),
                DocumentVersionResponse.from(version), parseRun);
    }

    private Ledger requireLedger(Long ledgerId) {
        return ledgerRepository.findById(ledgerId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }
}
