package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.g1_3.cellsure.domain.cycle.dto.PlanningYearOpenRequest;
import com.g1_3.cellsure.domain.cycle.repository.PlanningYearRepository;
import com.g1_3.cellsure.domain.cycle.service.PlanningYearService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/** API-SY-07 개설 연도 범위: 서버 시각(KST) 기준 올해와 다음 해만 받는다. 지난 해를 열면 진행 중인 회차 마감을 막을 수 있다. */
@ExtendWith(MockitoExtension.class)
class PlanningYearServiceTest {

    static final ZoneId KST = ZoneId.of("Asia/Seoul");

    @Mock PlanningYearRepository repository;
    @Mock UserQueryService userQueryService;

    PlanningYearService service;

    @BeforeEach
    void setUp() {
        // 2026-12-31 23:30 KST(UTC로는 14:30). 올해는 2026, 다음 해는 2027이다.
        service = serviceAt(Instant.parse("2026-12-31T14:30:00Z"));
    }

    @Test
    void 지난_해와_다다음_해는_400이고_아무것도_만들지_않는다() {
        for (int year : new int[] {2025, 2028}) {
            assertThatThrownBy(() -> service.open(1L, new PlanningYearOpenRequest(year)))
                    .isInstanceOfSatisfying(BusinessException.class, e -> {
                        assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST);
                        assertThat(e.getMessage()).isEqualTo("planning_year는 올해(2026)나 다음 해(2027)만 개설할 수 있습니다.");
                    });
        }
        verify(repository, never()).lockYear(anyInt());
        verify(repository, never()).insertLedgers(anyInt(), any());
    }

    @Test
    void 올해와_다음_해는_개설한다() {
        given(repository.hasGapPolicy()).willReturn(true);
        given(repository.hasFullReviewTemplate()).willReturn(true);
        given(repository.insertCycles(anyInt(), any())).willReturn(12);

        assertThat(service.open(1L, new PlanningYearOpenRequest(2026)).planningYear()).isEqualTo(2026);
        assertThat(service.open(1L, new PlanningYearOpenRequest(2027)).planningYear()).isEqualTo(2027);
        verify(repository).insertAudit(anyLong(), eq(2027), anyString(), any());
    }

    @Test
    void 올해는_UTC가_아니라_서버_시각대로_정한다() {
        // 2026-12-31 15:30 UTC는 KST로 2027-01-01 00:30이라 2026은 지난 해다.
        PlanningYearService newYear = serviceAt(Instant.parse("2026-12-31T15:30:00Z"));

        assertThatThrownBy(() -> newYear.open(1L, new PlanningYearOpenRequest(2026)))
                .isInstanceOf(BusinessException.class)
                .hasMessage("planning_year는 올해(2027)나 다음 해(2028)만 개설할 수 있습니다.");
    }

    private PlanningYearService serviceAt(Instant instant) {
        return new PlanningYearService(repository, userQueryService, JsonMapper.builder().build(),
                Clock.fixed(instant, KST));
    }
}
