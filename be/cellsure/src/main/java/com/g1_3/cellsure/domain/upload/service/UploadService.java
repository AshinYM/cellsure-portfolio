package com.g1_3.cellsure.domain.upload.service;

import java.io.ByteArrayInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.HexFormat;
import java.util.Locale;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.service.GapCalculationService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository;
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
 * 1. 수락 전 검사: 필수값, 경계 월, 확장자·ZIP 서명(.xlsx만. .xlsb는 Q-I1 미결), 열람 범위, 확인된 양식 설정, 회차 귀속
 * 2. 한 트랜잭션: 원본 보관 → file_assets → 새 버전(원장 잠금·대체됨 처리) → 파싱·적재 → 감사 기록.
 *    실패하면 DB는 되돌리고 보관한 원본도 지운다
 * 3. 커밋 뒤: 갭 계산과 자동 Ping. 갭 기준이 없는 등 갭을 못 구해도 업로드는 성공으로 둔다(재계산은 GET 갭에서)
 */
@Service
public class UploadService {

    private static final Logger log = LoggerFactory.getLogger(UploadService.class);

    static final String XLSX = "XLSX";
    static final String XLSX_EXTENSION = ".xlsx";
    /** xlsx는 ZIP 컨테이너다. 이 서명이 없으면 손상·위장 파일로 본다. */
    static final byte[] ZIP_SIGNATURE = {'P', 'K', 3, 4};
    /** MVP는 합성 데이터만 쓴다(기획서 11.1, M7-1). 실제·마스킹 자료 업로드 구분은 운영 이관 때 정한다. */
    static final String DATA_ORIGIN = "SYNTHETIC";
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_UPLOADED = "VERSION_UPLOADED";
    static final String AUDIT_TARGET_TYPE = "DOCUMENT_VERSION";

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

    public UploadService(VersionAccessService versionAccessService, UploadQueryRepository uploadQueryRepository,
            FileStorage fileStorage, FileAssetRepository fileAssetRepository,
            DocumentVersionService documentVersionService, DocumentVersionRepository documentVersionRepository,
            WorkbookLoadService workbookLoadService, ParsedDataQueryRepository parsedDataQueryRepository,
            GapCalculationService gapCalculationService, AuditEventRepository auditEventRepository,
            TransactionTemplate transactionTemplate, Clock clock) {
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
    }

    public UploadResponse upload(long actorId, UploadCommand command) {
        validate(command);
        versionAccessService.requireLedger(actorId, command.ledgerId());
        Long templateRevisionId = uploadQueryRepository.findLatestConfirmedTemplateRevisionId(command.templateId())
                .orElseThrow(() -> new BusinessException(ErrorCode.DECISION_REQUIRED, "확인을 마친 양식 설정이 없습니다."));
        if (command.cycleTargetId() != null && !uploadQueryRepository.findCycleTargetLedgerId(command.cycleTargetId())
                .map(command.ledgerId()::equals).orElse(false)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "회차 제출 대상이 선택한 원장의 것이 아닙니다.");
        }

        String storageKey = "ledgers/" + command.ledgerId() + "/" + UUID.randomUUID() + XLSX_EXTENSION;
        Accepted accepted = acceptInTransaction(actorId, command, templateRevisionId, storageKey);
        calculateGaps(accepted.documentVersionId());

        DocumentVersion version = documentVersionRepository.findById(accepted.documentVersionId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        ParseRunResponse parseRun = parsedDataQueryRepository.findParseRun(accepted.parseRunId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return new UploadResponse(DocumentVersionResponse.from(version), parseRun);
    }

    private Accepted acceptInTransaction(long actorId, UploadCommand command, Long templateRevisionId,
            String storageKey) {
        try {
            return transactionTemplate.execute(status -> {
                OffsetDateTime now = OffsetDateTime.now(clock);
                fileStorage.store(storageKey, command.content());
                FileAsset asset = fileAssetRepository.save(FileAsset.create(storageKey, command.originalName(), XLSX,
                        sha256(command.content()), command.content().length, DATA_ORIGIN, actorId, now));
                DocumentVersion version = documentVersionService.create(new NewDocumentVersion(command.ledgerId(),
                        command.templateId(), asset.getId(), command.cycleTargetId(), command.uploadComment(),
                        command.actualThroughMonth(), actorId));
                long parseRunId = workbookLoadService.load(version.getId(), templateRevisionId,
                        new ByteArrayInputStream(command.content())).parseRunId();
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

    /** 업로드는 이미 커밋됐다. 갭을 못 구한 사유는 로그로 남기고 GET 갭에서 다시 볼 수 있다. */
    private void calculateGaps(Long documentVersionId) {
        try {
            gapCalculationService.calculate(documentVersionId);
        } catch (RuntimeException e) {
            log.warn("업로드 뒤 갭 계산 실패: document_version_id={}, 원인={}", documentVersionId, e.getMessage());
        }
    }

    private void discard(String storageKey) {
        try {
            fileStorage.delete(storageKey);
        } catch (RuntimeException e) {
            log.error("실패한 업로드의 원본 삭제 실패: storage_key={}", storageKey, e);
        }
    }

    private static void validate(UploadCommand command) {
        if (command.ledgerId() == null || command.templateId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "ledger_id와 template_id는 필수입니다.");
        }
        Integer month = command.actualThroughMonth();
        if (month != null && (month < 1 || month > 12)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "경계 월은 1~12 사이여야 합니다.");
        }
        byte[] content = command.content();
        if (content == null || content.length == 0) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "업로드할 파일이 비어 있습니다.");
        }
        String name = command.originalName();
        if (name == null || !name.toLowerCase(Locale.ROOT).endsWith(XLSX_EXTENSION) || !startsWithZipSignature(content)) {
            throw new BusinessException(ErrorCode.UNREADABLE_FILE, ".xlsx 파일만 올릴 수 있습니다.");
        }
    }

    private static boolean startsWithZipSignature(byte[] content) {
        if (content.length < ZIP_SIGNATURE.length) {
            return false;
        }
        for (int i = 0; i < ZIP_SIGNATURE.length; i++) {
            if (content[i] != ZIP_SIGNATURE[i]) {
                return false;
            }
        }
        return true;
    }

    private static String sha256(byte[] content) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(content));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256을 쓸 수 없습니다.", e);
        }
    }
}
