package com.g1_3.cellsure.domain.upload.service;

import java.time.YearMonth;
import java.util.List;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck;
import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck.Change;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 승인본의 확정 계획·마감 실적을 바꾼 월별 회신은 받지 않는다(12/3 PM 결정, D-15·FR-M2-18).
 * 과거 달을 고치려면 그 승인을 철회해 회차를 다시 연 뒤 올린다. 범위는 ConfirmedValueCheck.blocking.
 * 업로드 트랜잭션 안에서 적재 직후 부른다. 원장은 새 버전 생성 때 잠겨 있어 현재 승인본이 그 사이 바뀌지 않는다.
 */
@Component
public class ConfirmedValueGuard {

    static final String ISSUE_TYPE = "CONFIRMED_VALUE_CHANGED";
    static final int MAX_DETAILS = 100;

    private final UploadQueryRepository uploadQueryRepository;
    private final LedgerRepository ledgerRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;

    public ConfirmedValueGuard(UploadQueryRepository uploadQueryRepository, LedgerRepository ledgerRepository,
            ReviewEventRepository reviewEventRepository, ParsedDataQueryRepository parsedDataQueryRepository) {
        this.uploadQueryRepository = uploadQueryRepository;
        this.ledgerRepository = ledgerRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
    }

    /** 회차 없는 기준선 업로드와 첨부2·3은 비교할 승인본이 없어 보지 않는다. */
    public void requireUnchanged(DocumentVersion version, long parseRunId) {
        if (version.getCycleTargetId() == null
                || !UploadService.FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(version.getLedgerId()))) {
            return;
        }
        Long confirmedRun = ledgerRepository.findById(version.getLedgerId())
                .map(Ledger::getCurrentReviewEventId)
                .flatMap(reviewEventRepository::findById)
                .map(ReviewEvent::getParseRunId)
                .orElse(null);
        if (confirmedRun == null) {
            return;
        }
        YearMonth cycleMonth = uploadQueryRepository.findTargetAttribution(version.getCycleTargetId())
                .map(target -> YearMonth.from(target.collectionMonth()))
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        List<Change> blocking = ConfirmedValueCheck.blocking(ConfirmedValueCheck.compare(
                parsedDataQueryRepository.findCells(confirmedRun, null, null),
                parsedDataQueryRepository.findCells(parseRunId, null, null)), cycleMonth);
        if (blocking.isEmpty()) {
            return;
        }
        // shortcut: 비교 셀에 시트 이름이 없어 sheet는 비우고 안내문에 기간을 붙인다. 화면에서 시트가 필요하면 셀 조회에 시트를 더한다.
        List<ErrorDetail> details = blocking.stream().limit(MAX_DETAILS)
                .map(c -> (ErrorDetail) new ErrorDetail.UploadBlock(ISSUE_TYPE, null, c.current().cellValueSourceCell(),
                        YearMonth.from(c.current().cellValuePeriodStart()) + " " + ConfirmedValueCheck.message(c)))
                .toList();
        throw new BusinessException(ErrorCode.UPLOAD_BLOCKED, "승인본의 확정 계획·마감 실적과 다른 칸 " + blocking.size()
                + "건이 있어 받지 않았습니다. 지난 달을 고치려면 그 달 승인을 철회해 회차를 다시 연 뒤 올리세요.", details);
    }
}
