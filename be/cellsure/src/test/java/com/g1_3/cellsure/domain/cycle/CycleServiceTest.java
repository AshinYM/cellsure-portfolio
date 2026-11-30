package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.cycle.service.CycleService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.response.CursorPage;

@ExtendWith(MockitoExtension.class)
class CycleServiceTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");

    @Mock CycleQueryRepository cycleQueryRepository;
    @Mock VersionAccessService versionAccessService;
    @InjectMocks CycleService service;

    @Test
    void 경영기획은_전체_회차를_본다() {
        given(versionAccessService.visibleOrganizationIds(8L)).willReturn(Optional.empty());
        given(cycleQueryRepository.findCycles(null, null, null)).willReturn(List.of(cycle(1L), cycle(2L)));

        CursorPage<CycleResponse> page = service.list(8L, null, null);

        assertThat(page.items()).extracting(CycleResponse::collectionCycleId).containsExactly(1L, 2L);
        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void 조직_담당자는_자기_조직이_제출_대상인_회차만_보고_쪽을_넘기면_다음_커서를_받는다() {
        given(versionAccessService.visibleOrganizationIds(7L)).willReturn(Optional.of(Set.of(5L)));
        given(cycleQueryRepository.findCycles(Set.of(5L), 1L, 2)).willReturn(List.of(cycle(2L), cycle(3L)));

        CursorPage<CycleResponse> page = service.list(7L, 1L, 1);

        assertThat(page.items()).extracting(CycleResponse::collectionCycleId).containsExactly(2L);
        assertThat(page.nextCursor()).isEqualTo("2");
    }

    static CycleResponse cycle(long id) {
        return new CycleResponse(id, 2026, LocalDate.of(2026, (int) id, 1), 1L, null, "OPEN", null, null, AT, 1);
    }
}
