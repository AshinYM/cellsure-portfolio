package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;

@ExtendWith(MockitoExtension.class)
class ReviewStagesTest {

    static final long VERSION_ID = 23L;
    static final long RUN_ID = 61L;
    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-24T09:00:00+09:00");

    @Mock ReviewEventRepository reviewEventRepository;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;

    ReviewStages stages() {
        return new ReviewStages(reviewEventRepository, parsedDataQueryRepository);
    }

    static DocumentVersion version(Long cycleTargetId) {
        DocumentVersion version = DocumentVersion.create(10L, 1L, cycleTargetId, 3, 22L, 501L, "", null,
                WorkflowStatus.PENDING_REVIEW, 7L, AT);
        ReflectionTestUtils.setField(version, "id", VERSION_ID);
        return version;
    }

    void givenGaps(List<Long> exceeding) {
        given(reviewEventRepository.existsByDocumentVersionIdAndAction(VERSION_ID, ReviewAction.SUBMIT))
                .willReturn(false);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(RUN_ID));
        given(parsedDataQueryRepository.hasGapComparison(RUN_ID)).willReturn(true);
        given(parsedDataQueryRepository.findExceedingGapCellIds(RUN_ID)).willReturn(exceeding);
    }

    @Test
    void 월별_버전에_기준_초과_갭이_있고_검토_요청_전이면_소명_전이다() {
        givenGaps(List.of(301L));

        assertThat(stages().stageOf(version(70L))).isEqualTo(Stage.REASON_PENDING);
    }

    @Test
    void 기준_초과_갭이_0건이면_요청_없이_검토_큐다() {
        givenGaps(List.of());

        assertThat(stages().stageOf(version(70L))).isEqualTo(Stage.IN_QUEUE);
    }

    @Test
    void 검토_요청을_했으면_검토_큐다() {
        given(reviewEventRepository.existsByDocumentVersionIdAndAction(VERSION_ID, ReviewAction.SUBMIT))
                .willReturn(true);

        assertThat(stages().stageOf(version(70L))).isEqualTo(Stage.IN_QUEUE);
    }

    @Test
    void 회차_없는_기준선은_바로_검토_큐다() {
        assertThat(stages().stageOf(version(null))).isEqualTo(Stage.IN_QUEUE);
    }

    @Test
    void 갭_계산이_끝나지_않은_버전은_0건으로_보지_않는다() {
        given(reviewEventRepository.existsByDocumentVersionIdAndAction(VERSION_ID, ReviewAction.SUBMIT))
                .willReturn(false);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(RUN_ID));
        given(parsedDataQueryRepository.hasGapComparison(RUN_ID)).willReturn(false);

        assertThat(stages().stageOf(version(70L))).isEqualTo(Stage.GAPS_NOT_READY);
    }

    @Test
    void 성공한_파싱이_없으면_갭_계산_전이다() {
        given(reviewEventRepository.existsByDocumentVersionIdAndAction(VERSION_ID, ReviewAction.SUBMIT))
                .willReturn(false);
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.empty());

        assertThat(stages().stageOf(version(70L))).isEqualTo(Stage.GAPS_NOT_READY);
    }

    @Test
    void 기준_초과_갭_ID는_최신_수치_실행의_것이다() {
        given(parsedDataQueryRepository.findLatestSucceededParseRunId(VERSION_ID)).willReturn(Optional.of(RUN_ID));
        given(parsedDataQueryRepository.findExceedingGapCellIds(RUN_ID)).willReturn(List.of(301L, 302L));

        assertThat(stages().exceedingGapCellIds(version(70L))).containsExactly(301L, 302L);
    }
}
