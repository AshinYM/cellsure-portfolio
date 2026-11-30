package com.g1_3.cellsure.domain.export;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository.StoredCell;
import com.g1_3.cellsure.domain.export.service.ExportService;
import com.g1_3.cellsure.domain.export.service.ExportService.ExportFile;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

@ExtendWith(MockitoExtension.class)
class ExportServiceTest {

    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-16T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final long PLANNER = 8L;
    static final long EVENT = 30L;
    static final long RUN = 40L;

    @Mock UserQueryService userQueryService;
    @Mock ReviewEventRepository reviewEventRepository;
    @Mock ExportQueryRepository exportQueryRepository;
    @Mock FileStorage fileStorage;
    @Mock AuditEventRepository auditEventRepository;

    ExportService service;

    @BeforeEach
    void setUp() {
        service = new ExportService(userQueryService, reviewEventRepository, exportQueryRepository, fileStorage,
                auditEventRepository, CLOCK);
    }

    @Test
    void 승인본의_원본_사본에_원래_단위로_승인_숫자를_써서_돌려주고_감사_기록을_남긴다() throws IOException {
        given(reviewEventRepository.findById(EVENT)).willReturn(Optional.of(event(ReviewAction.APPROVE)));
        given(exportQueryRepository.findSource(EVENT)).willReturn(Optional.of(
                new ExportQueryRepository.Source("FULL_REVIEW", "ledgers/1/a.xlsx", "조직A_회신.xlsx")));
        given(fileStorage.open("ledgers/1/a.xlsx")).willReturn(new ByteArrayInputStream(workbook()));
        // 억원 입력(배수 100000)은 원래 단위로 되돌려 쓴다
        given(exportQueryRepository.findCells(RUN)).willReturn(List.of(
                new StoredCell("OpEx", "R6", new BigDecimal("150000"), new BigDecimal("100000"))));

        ExportFile file = service.export(PLANNER, List.of(EVENT));

        assertThat(file.fileName()).isEqualTo("승인본_조직A_회신.xlsx");
        try (XSSFWorkbook result = new XSSFWorkbook(new ByteArrayInputStream(file.content()))) {
            assertThat(result.getSheet("OpEx").getRow(5).getCell(17).getNumericCellValue()).isEqualTo(1.5);
        }
        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("APPROVED_NUMBERS_EXPORTED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo(String.valueOf(EVENT));
    }

    @Test
    void 승인본은_한_번에_하나만_받는다() {
        assertRejected(List.of(), ErrorCode.INVALID_REQUEST);
        assertRejected(List.of(EVENT, 31L), ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 승인_사건이_아니거나_첨부2_3이면_INVALID_REQUEST_없으면_NOT_FOUND() {
        given(reviewEventRepository.findById(EVENT)).willReturn(Optional.of(event(ReviewAction.REJECT)));
        assertRejected(List.of(EVENT), ErrorCode.INVALID_REQUEST);

        given(reviewEventRepository.findById(EVENT)).willReturn(Optional.of(event(ReviewAction.APPROVE)));
        given(exportQueryRepository.findSource(EVENT)).willReturn(Optional.of(
                new ExportQueryRepository.Source("PARSE_ONLY", "k", "첨부2.xlsx")));
        assertRejected(List.of(EVENT), ErrorCode.INVALID_REQUEST);

        given(reviewEventRepository.findById(EVENT)).willReturn(Optional.empty());
        assertRejected(List.of(EVENT), ErrorCode.NOT_FOUND);
    }

    @Test
    void 경영기획이_아니면_원본을_읽지도_감사_기록을_남기지도_않고_거부한다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(userQueryService).requirePlanner(7L);

        assertThatThrownBy(() -> service.export(7L, List.of(EVENT))).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        verifyNoInteractions(reviewEventRepository, exportQueryRepository, fileStorage, auditEventRepository);
    }

    private void assertRejected(List<Long> ids, ErrorCode expected) {
        assertThatThrownBy(() -> service.export(PLANNER, ids)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
        verify(auditEventRepository, never()).save(any());
    }

    private static ReviewEvent event(ReviewAction action) {
        try {
            var constructor = ReviewEvent.class.getDeclaredConstructor();
            constructor.setAccessible(true);
            ReviewEvent event = constructor.newInstance();
            ReflectionTestUtils.setField(event, "id", EVENT);
            ReflectionTestUtils.setField(event, "parseRunId", RUN);
            ReflectionTestUtils.setField(event, "action", action);
            return event;
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }

    private static byte[] workbook() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            workbook.createSheet("OpEx").createRow(5).createCell(17).setCellValue(1);
            workbook.write(out);
            return out.toByteArray();
        }
    }
}
