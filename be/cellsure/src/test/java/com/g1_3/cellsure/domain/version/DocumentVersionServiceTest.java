package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.dto.NewDocumentVersion;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.service.DocumentVersionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class DocumentVersionServiceTest {

    static final long LEDGER_ID = 10L;
    static final long TEMPLATE_ID = 3L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock
    LedgerRepository ledgerRepository;

    @Mock
    DocumentVersionRepository documentVersionRepository;

    DocumentVersionService service;

    @BeforeEach
    void setUp() {
        service = new DocumentVersionService(ledgerRepository, documentVersionRepository, CLOCK);
        lenient().when(documentVersionRepository.save(any())).thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    void 첫_버전은_1번이고_이전_버전과_비교_기준이_없다() {
        givenLedger(null);
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.empty());

        DocumentVersion created = service.create(request("연초 계획"));

        assertThat(created.getLedgerId()).isEqualTo(LEDGER_ID);
        assertThat(created.getVersionNo()).isEqualTo(1);
        assertThat(created.getPreviousDocumentVersionId()).isNull();
        assertThat(created.getComparisonBaselineReviewEventId()).isNull();
        assertThat(created.getAppUserId()).isEqualTo(7L);
        assertThat(created.getCreatedAt()).isEqualTo(OffsetDateTime.now(CLOCK));
    }

    @Test
    void 두번째_버전은_앞_버전을_이전_버전으로_원장의_현재_승인을_비교_기준으로_고정한다() {
        // v1 승인 → v2 반려 → v3 제출: 이전 버전은 v2, 비교 기준은 v1 승인 사건(ERD README 2장 예시)
        givenLedger(500L);
        DocumentVersion v2 = existingVersion(22L, 2);
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.of(v2));

        DocumentVersion created = service.create(request("재제출"));

        assertThat(created.getVersionNo()).isEqualTo(3);
        assertThat(created.getPreviousDocumentVersionId()).isEqualTo(22L);
        assertThat(created.getComparisonBaselineReviewEventId()).isEqualTo(500L);
    }

    @Test
    void 생성_사유를_생략하면_빈_문자열로_저장한다() {
        givenLedger(null);
        given(documentVersionRepository.findTopByLedgerIdOrderByVersionNoDesc(LEDGER_ID)).willReturn(Optional.empty());

        assertThat(service.create(request(null)).getUploadComment()).isEmpty();
    }

    @Test
    void 원장이_없으면_NOT_FOUND() {
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.empty());

        assertThatThrownBy(() -> service.create(request("x")))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
        verify(documentVersionRepository, never()).save(any());
    }

    @Test
    void 양식이_원장과_다르면_INVALID_REQUEST() {
        givenLedger(null);
        NewDocumentVersion wrongTemplate = new NewDocumentVersion(LEDGER_ID, 99L, 1L, null, "x", null, 7L);

        assertThatThrownBy(() -> service.create(wrongTemplate))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        verify(documentVersionRepository, never()).save(any());
    }

    private void givenLedger(Long currentReviewEventId) {
        Ledger ledger = newInstance(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", LEDGER_ID);
        ReflectionTestUtils.setField(ledger, "templateId", TEMPLATE_ID);
        ReflectionTestUtils.setField(ledger, "currentReviewEventId", currentReviewEventId);
        given(ledgerRepository.findByIdForUpdate(LEDGER_ID)).willReturn(Optional.of(ledger));
    }

    private static DocumentVersion existingVersion(long id, int versionNo) {
        DocumentVersion version = DocumentVersion.create(LEDGER_ID, 1L, null, versionNo, null, null, "",
                null, 7L, OffsetDateTime.now(CLOCK));
        ReflectionTestUtils.setField(version, "id", id);
        return version;
    }

    private static NewDocumentVersion request(String comment) {
        return new NewDocumentVersion(LEDGER_ID, TEMPLATE_ID, 1L, null, comment, null, 7L);
    }

    private static <T> T newInstance(Class<T> type) {
        try {
            var constructor = type.getDeclaredConstructor();
            constructor.setAccessible(true);
            return constructor.newInstance();
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }
}
