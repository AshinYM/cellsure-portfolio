package com.g1_3.cellsure.domain.export.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.math.MathContext;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.stereotype.Service;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository.Source;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository.StoredCell;
import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter.ApprovedCell;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

/**
 * 승인 숫자 원래 양식 .xlsx 내려받기(CELL-95, API-AG-08, FR-M4-05). 경영기획만 한다. Contingency는 넣지 않는다(11/9).
 * shortcut: 빈 첨부1 .xlsx 양식이 없어(Q-C5) 승인된 버전이 올린 원본을 양식 사본으로 쓰고,
 * 출력 단위가 미결이라(D-07) 승인본 하나씩 내려받는다. 빈 양식·묶음 단위가 정해지면 이 서비스만 바꾼다.
 * 트랜잭션으로 묶지 않는다: 묶으면 S3 원본 읽기·엑셀 생성 내내 DB 연결을 붙잡는다. 읽는 승인 사건·셀은 바뀌지 않는 값이고,
 * 쓰는 것은 마지막 감사 기록 하나(저장소가 자기 트랜잭션으로 저장)다.
 */
@Service
public class ExportService {

    static final String FULL_REVIEW = "FULL_REVIEW";
    static final String AUDIT_ACTION = "APPROVED_NUMBERS_EXPORTED";
    static final String AUDIT_TARGET = "REVIEW_EVENT";
    static final String FILE_PREFIX = "승인본_";

    private final UserQueryService userQueryService;
    private final ReviewEventRepository reviewEventRepository;
    private final ExportQueryRepository exportQueryRepository;
    private final FileStorage fileStorage;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;

    public ExportService(UserQueryService userQueryService, ReviewEventRepository reviewEventRepository,
            ExportQueryRepository exportQueryRepository, FileStorage fileStorage,
            AuditEventRepository auditEventRepository, Clock clock) {
        this.userQueryService = userQueryService;
        this.reviewEventRepository = reviewEventRepository;
        this.exportQueryRepository = exportQueryRepository;
        this.fileStorage = fileStorage;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
    }

    public record ExportFile(String fileName, byte[] content) {
    }

    public ExportFile export(long actorId, List<Long> reviewEventIds) {
        userQueryService.requirePlanner(actorId);
        if (reviewEventIds == null || reviewEventIds.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "내려받을 승인본을 고르세요.");
        }
        if (reviewEventIds.size() > 1) {
            throw new BusinessException(ErrorCode.DECISION_REQUIRED,
                    "여러 승인본을 묶는 출력 단위가 정해지지 않아 승인본 하나씩 내려받습니다(D-07).");
        }
        long eventId = reviewEventIds.getFirst();
        ReviewEvent event = reviewEventRepository.findById(eventId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (event.getAction() != ReviewAction.APPROVE || event.getParseRunId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "승인 사건만 내려받을 수 있습니다.");
        }
        Source source = exportQueryRepository.findSource(eventId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!FULL_REVIEW.equals(source.workflowScope())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "첨부2·3은 내보내지 않습니다.");
        }

        List<ApprovedCell> cells = exportQueryRepository.findCells(event.getParseRunId()).stream()
                .map(ExportService::inOriginalUnit)
                .toList();
        byte[] content = ApprovedWorkbookWriter.write(read(source.storageKey()), cells);
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_ACTION, AUDIT_TARGET, String.valueOf(eventId),
                OffsetDateTime.now(clock)));
        return new ExportFile(FILE_PREFIX + source.originalName(), content);
    }

    /** 정규값(천원)을 원본에 적힌 단위로 되돌린다. */
    private static ApprovedCell inOriginalUnit(StoredCell cell) {
        BigDecimal multiplier = cell.unitMultiplier() == null ? BigDecimal.ONE : cell.unitMultiplier();
        return new ApprovedCell(cell.sheet(), cell.cell(),
                cell.normalizedValue().divide(multiplier, MathContext.DECIMAL64));
    }

    private byte[] read(String storageKey) {
        try (InputStream in = fileStorage.open(storageKey)) {
            return in.readAllBytes();
        } catch (IOException e) {
            throw new UncheckedIOException("원본 읽기 실패: " + storageKey, e);
        }
    }
}
