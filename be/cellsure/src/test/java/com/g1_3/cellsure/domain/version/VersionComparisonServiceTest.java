package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;
import java.util.stream.IntStream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ComparableCell;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.domain.version.service.VersionComparisonService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class VersionComparisonServiceTest {

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ParsedDataQueryRepository parsedDataQueryRepository;

    @InjectMocks
    VersionComparisonService service;

    @Test
    void 각_버전의_최근_성공_파싱_결과를_필터와_함께_읽어_비교한다() {
        givenVersion(1L, 11L, List.of(cell("T-01", "100")));
        givenVersion(2L, 22L, List.of(cell("T-01", "150")));

        Page<?> page = service.compare(1L, 2L, "외주용역비", "2026-04", null, null);

        assertThat(page.items()).hasSize(1);
        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void page_size가_있으면_정렬된_목록을_위치_커서로_나눈다() {
        List<ComparableCell> five = IntStream.range(0, 5).mapToObj(i -> cell("T-0" + i, "1")).toList();
        given(documentVersionRepository.existsById(1L)).willReturn(true);
        given(documentVersionRepository.existsById(2L)).willReturn(true);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(1L)).willReturn(Optional.of(11L));
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(2L)).willReturn(Optional.of(22L));
        given(parsedDataQueryRepository.findCells(11L, null, null)).willReturn(five);
        given(parsedDataQueryRepository.findCells(22L, null, null)).willReturn(List.of());

        Page<?> first = service.compare(1L, 2L, null, null, null, 2);
        Page<?> last = service.compare(1L, 2L, null, null, "4", 2);

        assertThat(first.items()).hasSize(2);
        assertThat(first.nextCursor()).isEqualTo("2");
        assertThat(last.items()).hasSize(1);
        assertThat(last.nextCursor()).isNull();
    }

    @Test
    void 성공한_파싱_결과가_없으면_PROCESSING_FAILED() {
        given(documentVersionRepository.existsById(1L)).willReturn(true);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(1L)).willReturn(Optional.empty());

        assertRejected(() -> service.compare(1L, 2L, null, null, null, null), ErrorCode.PROCESSING_FAILED);
    }

    @Test
    void 없는_버전이면_NOT_FOUND() {
        given(documentVersionRepository.existsById(1L)).willReturn(false);

        assertRejected(() -> service.compare(1L, 2L, null, null, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 잘못된_월_커서_page_size는_INVALID_REQUEST() {
        assertRejected(() -> service.compare(1L, 2L, null, "2026-4", null, null), ErrorCode.INVALID_REQUEST);
        assertRejected(() -> service.compare(1L, 2L, null, null, "-1", null), ErrorCode.INVALID_REQUEST);
        assertRejected(() -> service.compare(1L, 2L, null, null, "abc", null), ErrorCode.INVALID_REQUEST);
        assertRejected(() -> service.compare(1L, 2L, null, null, null, 0), ErrorCode.INVALID_REQUEST);
    }

    private void givenVersion(long versionId, long parseRunId, List<ComparableCell> cells) {
        given(documentVersionRepository.existsById(versionId)).willReturn(true);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(versionId)).willReturn(Optional.of(parseRunId));
        given(parsedDataQueryRepository.findCells(parseRunId, "외주용역비", YearMonth.of(2026, 4))).willReturn(cells);
    }

    private static ComparableCell cell(String key, String value) {
        LocalDate apr = LocalDate.of(2026, 4, 1);
        return new ComparableCell(key, new CellResponse((long) key.hashCode(), 1L, 1L, "E4", apr,
                apr.withDayOfMonth(30), "MONTH", "ESTIMATE", "AMOUNT", "KRW_1000", new BigDecimal(value), value,
                BigDecimal.ONE, "RECOGNIZED"));
    }

    private static void assertRejected(org.assertj.core.api.ThrowableAssert.ThrowingCallable call,
            ErrorCode expected) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
