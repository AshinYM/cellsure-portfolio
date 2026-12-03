package com.g1_3.cellsure.domain.upload.service;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.HexFormat;
import java.util.Optional;
import java.util.OptionalInt;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.service.GapCalculationService;
import com.g1_3.cellsure.domain.parse.service.WorkbookFileCheck;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.Prepared;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository.LedgerAttribution;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository.TargetAttribution;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.NewDocumentVersion;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.FileAsset;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.FileAssetRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.DocumentVersionService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

/**
 * 파일 수락·새 버전 생성·파싱(API-UP-03, FR-M1-12, FR-M2-01~04, FR-M8-05·06).
 * 1. 수락 전 검사: 필수값, 경계 월, 확장자·내용 형식(WorkbookFileCheck, .xlsx만. .xlsb는 Q-I1 미결), 열람 범위, 확인된 양식 설정, 회차 귀속
 * 2. 트랜잭션 밖: 엑셀 해석(형식 오류면 여기서 거부) → 원본 보관
 *    한 트랜잭션: file_assets → 새 버전(원장 잠금·대체됨 처리) → 적재 → 확정값 변동 차단(ConfirmedValueGuard) → 감사 기록.
 *    실패하면 DB는 되돌리고 보관한 원본도 지운다
 * 3. 커밋 뒤: 갭 계산과 자동 Ping. 갭 기준이 없는 등 갭을 못 구해도 업로드는 성공으로 둔다(재계산은 GET 갭에서)
 */
@Service
public class UploadService {

    private static final Logger log = LoggerFactory.getLogger(UploadService.class);

    static final String XLSX = "XLSX";
    /** MVP는 합성 데이터만 쓴다(기획서 11.1, M7-1). 실제·마스킹 자료 업로드 구분은 운영 이관 때 정한다. */
    static final String DATA_ORIGIN = "SYNTHETIC";
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_UPLOADED = "VERSION_UPLOADED";
    static final String AUDIT_TARGET_TYPE = "DOCUMENT_VERSION";
    /** 상태·사건을 만드는 첨부1 양식 범위. 계획 기준선과 월별 회신을 나누는 대상이다. */
    static final String FULL_REVIEW = "FULL_REVIEW";

    private final VersionAccessService versionAccessService;
    private final UploadQueryRepository uploadQueryRepository;
    private final FileStorage fileStorage;
    private final FileAssetRepository fileAssetRepository;
    private final DocumentVersionService documentVersionService;
    private final DocumentVersionRepository documentVersionRepository;
    private final WorkbookLoadService workbookLoadService;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapCalculationService gapCalculationService;
    private final AuditEventRepository auditEventRepository;
    private final TransactionTemplate transactionTemplate;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;
    private final ConfirmedValueGuard confirmedValueGuard;
    private final CycleMonthGuard cycleMonthGuard;

    public UploadService(VersionAccessService versionAccessService, UploadQueryRepository uploadQueryRepository,
            FileStorage fileStorage, FileAssetRepository fileAssetRepository,
            DocumentVersionService documentVersionService, DocumentVersionRepository documentVersionRepository,
            WorkbookLoadService workbookLoadService, ParsedDataQueryRepository parsedDataQueryRepository,
            GapCalculationService gapCalculationService, AuditEventRepository auditEventRepository,
            TransactionTemplate transactionTemplate, Clock clock, CycleLockGuard cycleLockGuard,
            ConfirmedValueGuard confirmedValueGuard, CycleMonthGuard cycleMonthGuard) {
        this.versionAccessService = versionAccessService;
        this.uploadQueryRepository = uploadQueryRepository;
        this.fileStorage = fileStorage;
        this.fileAssetRepository = fileAssetRepository;
        this.documentVersionService = documentVersionService;
        this.documentVersionRepository = documentVersionRepository;
        this.workbookLoadService = workbookLoadService;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapCalculationService = gapCalculationService;
        this.auditEventRepository = auditEventRepository;
        this.transactionTemplate = transactionTemplate;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
        this.confirmedValueGuard = confirmedValueGuard;
        this.cycleMonthGuard = cycleMonthGuard;
    }

    public UploadResponse upload(long actorId, UploadCommand command) {
        long size = validate(command);
        versionAccessService.requireLedger(actorId, command.ledgerId());
        Attribution attribution = checkAttribution(command);
        Long templateRevisionId = uploadQueryRepository.findLatestConfirmedTemplateRevisionId(command.templateId())
                .orElseThrow(() -> new BusinessException(ErrorCode.DECISION_REQUIRED, "확인을 마친 양식 설정이 없습니다."));

        String storageKey = "ledgers/" + command.ledgerId() + "/" + UUID.randomUUID() + WorkbookFileCheck.EXTENSION;
        Accepted accepted = acceptInTransaction(actorId, command, templateRevisionId, storageKey, size, attribution);
        calculateGaps(accepted.documentVersionId());

        DocumentVersion version = documentVersionRepository.findById(accepted.documentVersionId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        ParseRunResponse parseRun = parsedDataQueryRepository.findParseRun(accepted.parseRunId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return new UploadResponse(DocumentVersionResponse.from(version), parseRun);
    }

    /**
     * 엑셀 해석과 원본 저장은 트랜잭션 밖에서 한다. 트랜잭션은 원장 행을 잠그므로(DocumentVersionService.create),
     * 그 안에서 해석·S3 전송을 하면 그동안 같은 원장의 승인·반려·업로드가 기다리고 DB 연결도 붙잡힌다.
     * 형식 오류로 막힌 파일은 원본을 저장하기 전에 끝난다. 저장 뒤 트랜잭션이 실패하면 저장한 원본을 지운다.
     */
    private Accepted acceptInTransaction(long actorId, UploadCommand command, Long templateRevisionId,
            String storageKey, long size, Attribution attribution) {
        Prepared prepared = workbookLoadService.prepare(templateRevisionId, command.actualThroughMonth(),
                command.file());
        cycleMonthGuard.requireLedgerYear(attribution.fullReviewYear(), prepared);
        cycleMonthGuard.requireLedgerOrganization(attribution.fullReviewLedger(), prepared);
        cycleMonthGuard.require(attribution.cycleMonth(), command.actualThroughMonth(), prepared);
        String hash = sha256(command.file());
        try {
            fileStorage.store(storageKey, command.file());
            return transactionTemplate.execute(status -> {
                cycleLockGuard.requireOpenForTarget(command.cycleTargetId());
                cycleLockGuard.requireEarlierClosedForTarget(command.cycleTargetId());
                OffsetDateTime now = OffsetDateTime.now(clock);
                FileAsset asset = fileAssetRepository.save(FileAsset.create(storageKey, command.originalName(), XLSX,
                        hash, size, DATA_ORIGIN, actorId, now));
                DocumentVersion version = documentVersionService.create(new NewDocumentVersion(command.ledgerId(),
                        command.templateId(), asset.getId(), command.cycleTargetId(), command.uploadComment(),
                        command.actualThroughMonth(), actorId));
                long parseRunId = workbookLoadService.store(version.getId(), prepared).parseRunId();
                confirmedValueGuard.requireUnchanged(version, parseRunId);
                auditEventRepository.save(AuditEvent.record(actorId, AUDIT_UPLOADED, AUDIT_TARGET_TYPE,
                        String.valueOf(version.getId()), now));
                return new Accepted(version.getId(), parseRunId);
            });
        } catch (RuntimeException e) {
            discard(storageKey);
            throw e;
        }
    }

    private record Accepted(Long documentVersionId, Long parseRunId) {
    }

    /**
     * 업로드는 이미 커밋됐다. 갭을 못 구한 사유는 로그로 남기고 GET 갭에서 다시 볼 수 있다.
     * 업무 예외(갭 기준 없음 등)는 정한 안내문만, 그 밖의 예외는 원인을 찾을 수 있게 종류와 스택까지 남긴다.
     */
    private void calculateGaps(Long documentVersionId) {
        try {
            gapCalculationService.calculate(documentVersionId);
        } catch (BusinessException e) {
            log.warn("업로드 뒤 갭 계산 안 함: document_version_id={}, 원인={}", documentVersionId, e.getMessage());
        } catch (RuntimeException e) {
            log.error("업로드 뒤 갭 계산 실패: document_version_id={}", documentVersionId, e);
        }
    }

    /**
     * 회차 귀속(CELL-136, D-14는 11/19 PM 확인). 첨부1 원장의 첫 파일은 회차 없이 올려 승인하면 계획 기준선이 되고(기준선 업로드),
     * 그 뒤의 월별 회신은 같은 원장·같은 연도 회차의 제출 대상으로만 받는다. 회차 없는 버전은 제출 현황·갭 계산에 잡히지 않고,
     * 기준선 전에 받은 회신이 먼저 승인되면 계획 기준선이 되어 버리기 때문이다. 첨부2·3은 기준선이 없어 제출 대상만 확인한다.
     * shortcut: 원장 잠금 밖에서 읽어 기준선 승인과 동시에 들어온 업로드는 이전 상태로 판정된다. 동시 처리 규칙(D-12)이 정해지면 잠금 안으로 옮긴다.
     */
    private Attribution checkAttribution(UploadCommand command) {
        LedgerAttribution ledger = uploadQueryRepository.findLedgerAttribution(command.ledgerId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!ledger.templateId().equals(command.templateId())) {
            throw invalid("선택한 양식이 원장의 양식과 다릅니다.");
        }
        Long cycleTargetId = command.cycleTargetId();
        YearMonth cycleMonth = cycleTargetId == null ? null
                : checkCycleTarget(cycleTargetId, command.ledgerId(), ledger.planningYear());
        if (!FULL_REVIEW.equals(ledger.workflowScope())) {
            return new Attribution(Optional.empty(), OptionalInt.empty(), Optional.empty());
        }
        if (cycleTargetId == null && ledger.planApproved()) {
            throw invalid("계획 기준선이 이미 승인된 원장입니다. 월별 회신은 회차 제출 대상을 지정해 올립니다.");
        }
        if (cycleTargetId != null && !ledger.planApproved()) {
            throw invalid("계획 기준선이 승인되기 전에는 월별 회신을 받지 않습니다. 원장의 첫 파일은 회차 없이 올려 승인합니다.");
        }
        return new Attribution(Optional.ofNullable(cycleMonth), OptionalInt.of(ledger.planningYear()), Optional.of(ledger));
    }

    /** 월별 회신의 회차 월과, 첨부1(전체 검토) 원장이면 그 원장 연도·원장. */
    private record Attribution(Optional<YearMonth> cycleMonth, OptionalInt fullReviewYear,
            Optional<LedgerAttribution> fullReviewLedger) {
    }

    /** 확인한 제출 대상의 회차 월을 돌려준다. */
    private YearMonth checkCycleTarget(Long cycleTargetId, Long ledgerId, int ledgerYear) {
        TargetAttribution target = uploadQueryRepository.findTargetAttribution(cycleTargetId)
                .orElseThrow(() -> invalid("회차 제출 대상을 찾을 수 없습니다."));
        if (!target.ledgerId().equals(ledgerId)) {
            throw invalid("회차 제출 대상이 같은 원장의 것이 아닙니다.");
        }
        if (target.planningYear() != ledgerYear) {
            throw invalid("회차 제출 대상의 회차 연도가 원장의 계획 연도와 다릅니다.");
        }
        // 마감·미개시 회차는 받지 않는다(PingPong 계약 B, 11/27 PM. 409 CYCLE_CLOSED·CYCLE_NOT_OPENED). 마감일이 지나도
        // 열린 회차는 지연 제출로 받는다. 여기서는 해석 전에 빨리 거르고, 엇갈린 경우는 트랜잭션 안의 CycleLockGuard가 막는다.
        CycleLockGuard.requireOpen(target.cycleStatus());
        return YearMonth.from(target.collectionMonth());
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_REQUEST, message);
    }

    private void discard(String storageKey) {
        try {
            fileStorage.delete(storageKey);
        } catch (RuntimeException e) {
            log.error("실패한 업로드의 원본 삭제 실패: storage_key={}", storageKey, e);
        }
    }

    private static long validate(UploadCommand command) {
        if (command.ledgerId() == null || command.templateId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "ledger_id와 template_id는 필수입니다.");
        }
        Integer month = command.actualThroughMonth();
        if (month != null && (month < 1 || month > 12)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "경계 월은 1~12 사이여야 합니다.");
        }
        try {
            long size = command.file() == null ? 0 : Files.size(command.file());
            if (size == 0) {
                throw invalid("업로드할 파일이 비어 있습니다.");
            }
            WorkbookFileCheck.check(command.originalName(), command.file());
            return size;
        } catch (IOException e) {
            throw new BusinessException(ErrorCode.UNREADABLE_FILE);
        }
    }

    private static String sha256(Path file) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (DigestInputStream content = new DigestInputStream(Files.newInputStream(file), digest)) {
                content.transferTo(OutputStream.nullOutputStream());
            }
            return HexFormat.of().formatHex(digest.digest());
        } catch (IOException e) {
            throw new BusinessException(ErrorCode.UNREADABLE_FILE);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256을 쓸 수 없습니다.", e);
        }
    }
}
