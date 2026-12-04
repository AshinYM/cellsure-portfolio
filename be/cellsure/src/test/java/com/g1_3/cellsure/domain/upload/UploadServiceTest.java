package com.g1_3.cellsure.domain.upload;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.service.GapCalculationService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository.LedgerAttribution;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository.TargetAttribution;
import com.g1_3.cellsure.domain.upload.service.ConfirmedValueGuard;
import com.g1_3.cellsure.domain.upload.service.CycleMonthGuard;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.dto.NewDocumentVersion;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.FileAsset;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.FileAssetRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.DocumentVersionService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

@ExtendWith(MockitoExtension.class)
class UploadServiceTest {

    @TempDir
    Path uploads;

    static final long ACTOR = 7L;
    static final long LEDGER_ID = 10L;
    static final long TEMPLATE_ID = 3L;
    static final long TEMPLATE_REVISION_ID = 31L;
    static final long CYCLE_TARGET_ID = 70L;
    static final int YEAR = 2026;
    static final long VERSION_ID = 23L;
    static final long PARSE_RUN_ID = 61L;
    /** xlsx는 ZIP이라 PK\3\4로 시작한다. 파서는 목으로 대신한다. */
    static final byte[] XLSX = new byte[] {'P', 'K', 3, 4, 1, 2, 3};
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-16T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final OffsetDateTime NOW = OffsetDateTime.now(CLOCK);

    @Mock CycleLockGuard cycleLockGuard;
    @Mock ConfirmedValueGuard confirmedValueGuard;
    @Mock CycleMonthGuard cycleMonthGuard;
    @Mock VersionAccessService versionAccessService;
    @Mock UploadQueryRepository uploadQueryRepository;
    @Mock FileStorage fileStorage;
    @Mock FileAssetRepository fileAssetRepository;
    @Mock DocumentVersionService documentVersionService;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock WorkbookLoadService workbookLoadService;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;
    @Mock GapCalculationService gapCalculationService;
    @Mock AuditEventRepository auditEventRepository;
    @Mock PlatformTransactionManager transactionManager;

    UploadService service;
    Path xlsx;
    DocumentVersion version;

    @BeforeEach
    void setUp() {
        xlsx = write(uploads, XLSX);
        service = new UploadService(versionAccessService, uploadQueryRepository, fileStorage, fileAssetRepository,
                documentVersionService, documentVersionRepository, workbookLoadService, parsedDataQueryRepository,
                gapCalculationService, auditEventRepository, new TransactionTemplate(transactionManager), CLOCK, cycleLockGuard,
                confirmedValueGuard, cycleMonthGuard);
        version = DocumentVersion.create(LEDGER_ID, 900L, CYCLE_TARGET_ID, 2, 22L, 501L, "3월 회신", 3,
                WorkflowStatus.PENDING_REVIEW, ACTOR, NOW);
        ReflectionTestUtils.setField(version, "id", VERSION_ID);
        lenient().when(uploadQueryRepository.findLatestConfirmedTemplateRevisionId(TEMPLATE_ID))
                .thenReturn(Optional.of(TEMPLATE_REVISION_ID));
        // 기본은 계획 기준선이 승인된 첨부1 원장과 그 원장·연도의 제출 대상(월별 회신)
        lenient().when(uploadQueryRepository.findLedgerAttribution(LEDGER_ID))
                .thenReturn(Optional.of(new LedgerAttribution(TEMPLATE_ID, YEAR, true, "FULL_REVIEW", 1L, "F00", "조직")));
        lenient().when(uploadQueryRepository.findTargetAttribution(CYCLE_TARGET_ID))
                .thenReturn(Optional.of(new TargetAttribution(LEDGER_ID, YEAR, "OPEN", LocalDate.of(YEAR, 9, 1))));
        lenient().when(fileAssetRepository.save(any())).thenAnswer(invocation -> {
            FileAsset asset = invocation.getArgument(0);
            ReflectionTestUtils.setField(asset, "id", 900L);
            return asset;
        });
        lenient().when(documentVersionService.create(any())).thenReturn(version);
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(workbookLoadService.prepare(eq(TEMPLATE_REVISION_ID), any(), any(Path.class)))
                .thenReturn(null);
        lenient().when(workbookLoadService.store(eq(VERSION_ID), any()))
                .thenReturn(new LoadResult(PARSE_RUN_ID, 120, 118, List.of()));
        lenient().when(parsedDataQueryRepository.findParseRun(PARSE_RUN_ID)).thenReturn(Optional.of(
                new ParseRunResponse(PARSE_RUN_ID, VERSION_ID, TEMPLATE_REVISION_ID, "workbook-parser/1", "SUCCEEDED",
                        120, 118, NOW, NOW)));
    }

    @Test
    void 파일을_저장하고_새_버전을_만든_뒤_파싱해_버전과_실행을_돌려준다() {
        UploadResponse response = service.upload(ACTOR, command("ORG-A_3월.xlsx", xlsx, 3, CYCLE_TARGET_ID));

        ArgumentCaptor<String> key = ArgumentCaptor.forClass(String.class);
        verify(fileStorage).store(key.capture(), eq(xlsx));
        ArgumentCaptor<FileAsset> asset = ArgumentCaptor.forClass(FileAsset.class);
        verify(fileAssetRepository).save(asset.capture());
        assertThat(asset.getValue().getStorageKey()).isEqualTo(key.getValue()).startsWith("ledgers/10/");
        assertThat(asset.getValue().getOriginalName()).isEqualTo("ORG-A_3월.xlsx");
        assertThat(asset.getValue().getFileFormat()).isEqualTo("XLSX");
        assertThat(asset.getValue().getSizeBytes()).isEqualTo(XLSX.length);
        assertThat(asset.getValue().getSha256()).isEqualTo("e8b35476d2bd55232509d060f0e3b56737376d1848289eea711e974396ef2311");
        assertThat(asset.getValue().getAppUserId()).isEqualTo(ACTOR);

        verify(documentVersionService).create(new NewDocumentVersion(LEDGER_ID, TEMPLATE_ID, 900L, CYCLE_TARGET_ID,
                "3월 회신", 3, ACTOR));
        assertThat(response.version().documentVersionId()).isEqualTo(VERSION_ID);
        assertThat(response.parseRun().parseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(response.parseRun().parseRunRecognizedCellCount()).isEqualTo(118);
    }

    @Test
    void 업로드를_감사_기록에_남긴다() {
        service.upload(ACTOR, command("a.xlsx", xlsx, null, CYCLE_TARGET_ID));

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("VERSION_UPLOADED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo(String.valueOf(VERSION_ID));
    }

    @Test
    void 적재가_끝난_뒤_갭을_계산하고_갭_계산이_바꾼_row_version을_응답에_싣는다() {
        given(gapCalculationService.calculate(VERSION_ID)).willAnswer(invocation -> {
            ReflectionTestUtils.setField(version, "rowVersion", 2);
            return List.of();
        });

        UploadResponse response = service.upload(ACTOR, command("a.xlsx", xlsx, 3, CYCLE_TARGET_ID));

        InOrder order = inOrder(workbookLoadService, gapCalculationService);
        order.verify(workbookLoadService).store(eq(VERSION_ID), any());
        order.verify(gapCalculationService).calculate(VERSION_ID);
        assertThat(response.version().documentVersionRowVersion()).isEqualTo(2);
    }

    @Test
    void 갭_기준이_없어_갭을_못_구해도_업로드는_성공한다() {
        willThrow(new BusinessException(ErrorCode.DECISION_REQUIRED)).given(gapCalculationService).calculate(VERSION_ID);

        UploadResponse response = service.upload(ACTOR, command("a.xlsx", xlsx, 3, CYCLE_TARGET_ID));

        assertThat(response.version().documentVersionId()).isEqualTo(VERSION_ID);
    }

    @Test
    @ExtendWith(OutputCaptureExtension.class)
    void 갭_계산이_예상하지_못한_오류로_실패하면_예외_종류와_스택을_로그에_남기고_업로드는_성공한다(CapturedOutput output) {
        willThrow(new IllegalStateException()).given(gapCalculationService).calculate(VERSION_ID);

        UploadResponse response = service.upload(ACTOR, command("a.xlsx", xlsx, 3, CYCLE_TARGET_ID));

        assertThat(response.version().documentVersionId()).isEqualTo(VERSION_ID);
        assertThat(output).contains("java.lang.IllegalStateException").contains("\tat ");
    }

    @Test
    void 확장자가_xlsx가_아니거나_내용이_xlsx가_아니면_저장하지_않고_거부한다() {
        assertRejected(command("a.xlsb", xlsx, null, null), ErrorCode.UNREADABLE_FILE);
        assertRejected(command("a.xlsx", write(uploads, "not a zip".getBytes(StandardCharsets.UTF_8)), null, null),
                ErrorCode.UNREADABLE_FILE);
        assertRejected(command("a.xlsx", write(uploads, new byte[0]), null, null), ErrorCode.INVALID_REQUEST);
        // CELL-76: 구형 xls(OLE2)를 이름만 바꾼 파일은 이유를 구분해 알린다
        byte[] ole2 = {(byte) 0xD0, (byte) 0xCF, 0x11, (byte) 0xE0, (byte) 0xA1, (byte) 0xB1, 0x1A, (byte) 0xE1};
        assertThatThrownBy(() -> service.upload(ACTOR, command("매출분류코드.xlsx", write(uploads, ole2), null, null)))
                .hasMessageContaining("확장자와 내용이 다릅니다");
    }

    @Test
    void 필수값이_없거나_경계_월이_범위_밖이면_잘못된_요청이다() {
        assertRejected(new UploadCommand("a.xlsx", xlsx, null, TEMPLATE_ID, null, null, null),
                ErrorCode.INVALID_REQUEST);
        assertRejected(new UploadCommand("a.xlsx", xlsx, LEDGER_ID, null, null, null, null),
                ErrorCode.INVALID_REQUEST);
        assertRejected(command("a.xlsx", xlsx, 13, null), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 볼_수_없는_원장에는_올리지_못한다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireLedger(ACTOR,
                LEDGER_ID);

        assertRejected(command("a.xlsx", xlsx, null, null), ErrorCode.FORBIDDEN);
    }

    @Test
    void 확인된_양식_설정이_없으면_거부한다() {
        given(uploadQueryRepository.findLatestConfirmedTemplateRevisionId(TEMPLATE_ID)).willReturn(Optional.empty());

        assertRejected(command("a.xlsx", xlsx, null, CYCLE_TARGET_ID), ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 회차_제출_대상이_다른_원장의_것이면_거부한다() {
        given(uploadQueryRepository.findTargetAttribution(CYCLE_TARGET_ID))
                .willReturn(Optional.of(new TargetAttribution(99L, YEAR, "OPEN", LocalDate.of(YEAR, 9, 1))));

        assertRejected(command("a.xlsx", xlsx, null, CYCLE_TARGET_ID), ErrorCode.INVALID_REQUEST);
        verify(fileStorage, never()).store(any(), any());
    }

    @Test
    void 기준선_전_첨부1_원장은_회차_없이_받고_첨부2_3은_기준선_없이도_제출_대상으로_받는다() {
        given(uploadQueryRepository.findLedgerAttribution(LEDGER_ID))
                .willReturn(Optional.of(new LedgerAttribution(TEMPLATE_ID, YEAR, false, "FULL_REVIEW", 1L, "F00", "조직")));
        service.upload(ACTOR, command("a.xlsx", xlsx, null, null));

        given(uploadQueryRepository.findLedgerAttribution(LEDGER_ID))
                .willReturn(Optional.of(new LedgerAttribution(TEMPLATE_ID, YEAR, false, "PARSE_ONLY", 1L, "F00", "조직")));
        service.upload(ACTOR, command("a.xlsx", xlsx, null, CYCLE_TARGET_ID));

        verify(fileStorage, times(2)).store(any(), eq(xlsx));
    }

    @Test
    void 해석에_실패하면_원본을_저장하지_않고_오류를_그대로_알린다() {
        given(workbookLoadService.prepare(anyLong(), any(), any(Path.class)))
                .willThrow(new BusinessException(ErrorCode.UNREADABLE_FILE));

        assertThatThrownBy(() -> service.upload(ACTOR, command("a.xlsx", xlsx, null, CYCLE_TARGET_ID)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UNREADABLE_FILE));
        verify(fileStorage, never()).store(any(), any());
        verify(documentVersionService, never()).create(any());
        verify(gapCalculationService, never()).calculate(any());
    }

    @Test
    void 적재에_실패하면_저장한_원본을_지우고_오류를_그대로_알린다() {
        given(workbookLoadService.store(anyLong(), any())).willThrow(new IllegalStateException("적재 실패"));

        assertThatThrownBy(() -> service.upload(ACTOR, command("a.xlsx", xlsx, null, CYCLE_TARGET_ID)))
                .isInstanceOf(IllegalStateException.class);
        ArgumentCaptor<String> key = ArgumentCaptor.forClass(String.class);
        verify(fileStorage).store(key.capture(), eq(xlsx));
        verify(fileStorage).delete(key.getValue());
        verify(gapCalculationService, never()).calculate(any());
    }

    private static UploadCommand command(String name, Path file, Integer throughMonth, Long cycleTargetId) {
        return new UploadCommand(name, file, LEDGER_ID, TEMPLATE_ID, "3월 회신", throughMonth, cycleTargetId);
    }

    private void assertRejected(UploadCommand command, ErrorCode code) {
        assertThatThrownBy(() -> service.upload(ACTOR, command))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(code));
        verify(fileStorage, never()).store(any(), any());
        verify(documentVersionService, never()).create(any());
    }
}
