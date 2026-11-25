package com.g1_3.cellsure.domain.reason;

import static com.g1_3.cellsure.domain.gap.entity.ComparisonKind.PLAN_VS_CURRENT;
import static com.g1_3.cellsure.domain.gap.entity.ComparisonKind.PREVIOUS_VS_CURRENT;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.cell;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.reason;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.revision;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoMoreInteractions;

import java.math.BigDecimal;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.reason.dto.AccountAmountResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonGapResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.repository.ReasonCellQueryRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;

@ExtendWith(MockitoExtension.class)
class ReasonViewAssemblerTest {

    @Mock ReasonRevisionRepository reasonRevisionRepository;
    @Mock ReasonGapRepository reasonGapRepository;
    @Mock ReasonCellQueryRepository reasonCellQueryRepository;

    ReasonViewAssembler assembler;
    GapReason first;
    GapReason second;

    @BeforeEach
    void setUp() {
        assembler = new ReasonViewAssembler(reasonRevisionRepository, reasonGapRepository, reasonCellQueryRepository);
        first = reason(900L, 23L);
        second = reason(901L, 23L);
        // 900: 원문 1 → 원문 2 → 정리본 3, 901: 원문 1
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(List.of(900L, 901L)))
                .willReturn(List.of(
                        revision(950L, 900L, 1, ReasonKind.ORIGINAL),
                        revision(951L, 900L, 2, ReasonKind.ORIGINAL),
                        revision(952L, 900L, 3, ReasonKind.PLANNING),
                        revision(960L, 901L, 1, ReasonKind.ORIGINAL)));
        given(reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(Set.of(951L, 960L))).willReturn(List.of(
                link(1L, 951L, 301L), link(2L, 951L, 302L), link(3L, 960L, 303L)));
    }

    @Test
    void 현재_연결은_가장_최근_원문_개정의_셀이고_금액은_그_셀로_계산한다() {
        given(reasonCellQueryRepository.findCells(anyCollection())).willReturn(List.of(
                cell(301, 23, PLAN_VS_CURRENT, true, "50", "광고비"),
                cell(302, 23, PREVIOUS_VS_CURRENT, true, "10", "광고비"),
                cell(303, 23, PREVIOUS_VS_CURRENT, true, "-30000", "인건비")));

        List<ReasonView> views = assembler.views(List.of(first, second));

        ReasonView view = views.getFirst();
        assertThat(view.revisions()).extracting(ReasonRevisionResponse::reasonRevisionRevisionNo)
                .containsExactly(1, 2, 3);
        assertThat(view.links()).extracting(ReasonGapResponse::gapCellId).containsExactly(301L, 302L);
        assertThat(view.accountAmounts()).containsExactly(new AccountAmountResponse("광고비", BigDecimal.TEN));
        assertThat(views.get(1).links()).extracting(ReasonGapResponse::gapCellId).containsExactly(303L);
    }

    @Test
    void 다중_소명_검사용_연결_셀은_옛_개정의_셀을_포함하지_않는다() {
        assertThat(assembler.linkedCellIds(List.of(first, second))).containsExactlyInAnyOrder(301L, 302L, 303L);
        // 옛 원문 950의 연결은 읽지도 않는다. 그래서 수정하며 소명에서 뺀 셀은 다른 기존 소명을 고칠 때 붙일 수 있다.
        verify(reasonGapRepository).findByReasonRevisionIdInOrderByIdAsc(Set.of(951L, 960L));
        verifyNoMoreInteractions(reasonGapRepository);
    }

    private static ReasonGap link(long id, long revisionId, long gapCellId) {
        ReasonGap link = ReasonGap.of(revisionId, gapCellId);
        ReflectionTestUtils.setField(link, "id", id);
        return link;
    }
}
