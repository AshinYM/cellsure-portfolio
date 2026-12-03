package com.g1_3.cellsure.domain.upload;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.YearMonth;
import java.util.Optional;
import java.util.OptionalInt;

import org.junit.jupiter.api.Test;

import com.g1_3.cellsure.domain.upload.service.CycleMonthGuard;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/** 12/3 PM 가드레일 2: 회차 월 = 파일 실적 경계 월. */
class CycleMonthGuardTest {

    static final YearMonth JANUARY = YearMonth.of(2026, 1);
    static final String SHEET = "답안지_IFRS15後";

    @Test
    void 머리글과_지정_월이_회차_월과_같으면_통과한다() {
        assertThatCode(() -> CycleMonthGuard.require(JANUARY, null, SHEET, Optional.of(JANUARY))).doesNotThrowAnyException();
        assertThatCode(() -> CycleMonthGuard.require(JANUARY, 1, SHEET, Optional.of(JANUARY))).doesNotThrowAnyException();
    }

    @Test
    void 다른_해의_같은_달도_막는다() {
        assertBlocked(() -> CycleMonthGuard.require(JANUARY, null, SHEET, Optional.of(YearMonth.of(2025, 1))),
                "BOUNDARY_MISMATCH");
    }

    @Test
    void 지정_월이_다르면_머리글보다_먼저_알린다() {
        assertBlocked(() -> CycleMonthGuard.require(JANUARY, 3, SHEET, Optional.empty()), "BOUNDARY_MISMATCH");
    }

    @Test
    void 머리글을_읽지_못하면_막는다() {
        assertBlocked(() -> CycleMonthGuard.require(JANUARY, null, SHEET, Optional.empty()), "BOUNDARY_UNKNOWN");
    }

    @Test
    void 회차_없는_업로드는_보지_않는다() {
        assertThatCode(() -> new CycleMonthGuard().require(Optional.empty(), 3, null)).doesNotThrowAnyException();
    }

    // ---- 원장 연도 = 파일 원장 연도(기준선 포함) ----

    @Test
    void 파일_원장_연도가_원장_연도와_같으면_통과한다() {
        assertThatCode(() -> CycleMonthGuard.requireLedgerYear(2026, Optional.of(2026))).doesNotThrowAnyException();
    }

    @Test
    void 파일_원장_연도가_원장_연도와_다르면_막는다() {
        assertBlocked(() -> CycleMonthGuard.requireLedgerYear(2026, Optional.of(2027)), "BOUNDARY_MISMATCH");
        assertThatThrownBy(() -> CycleMonthGuard.requireLedgerYear(2026, Optional.of(2027)))
                .hasMessageContaining("2026").hasMessageContaining("2027");
    }

    @Test
    void 파일_원장_연도를_정하지_못하면_막는다() {
        assertBlocked(() -> CycleMonthGuard.requireLedgerYear(2026, Optional.empty()), "BOUNDARY_UNKNOWN");
    }

    @Test
    void 전체_검토_원장이_아니면_연도를_보지_않는다() {
        assertThatCode(() -> new CycleMonthGuard().requireLedgerYear(OptionalInt.empty(), null))
                .doesNotThrowAnyException();
    }

    private static void assertBlocked(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, String issueType) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class, e -> {
            org.assertj.core.api.Assertions.assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UPLOAD_BLOCKED);
            org.assertj.core.api.Assertions.assertThat(e.getDetails()).singleElement()
                    .isInstanceOfSatisfying(ErrorDetail.UploadBlock.class,
                            d -> org.assertj.core.api.Assertions.assertThat(d.issueType()).isEqualTo(issueType));
        });
    }
}
