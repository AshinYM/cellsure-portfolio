package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.dto.ReviewHistoryResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewReasonRepository;
import com.g1_3.cellsure.domain.version.service.ReviewHistoryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class ReviewHistoryServiceTest {

    @Mock
    DocumentVersionRepository documentVersionRepository;

    @Mock
    ReviewEventRepository reviewEventRepository;

    @Mock
    ReviewReasonRepository reviewReasonRepository;

    @InjectMocks
    ReviewHistoryService service;

    @Test
    void 사건을_발생_순서대로_돌려주고_그_사건들의_소명_연결을_함께_조회한다() {
        DocumentVersion version = TestEntities.version(21L, 10L, 1, WorkflowStatus.PENDING_REVIEW, 7L);
        ReviewEvent approve = version.approve(40L, null, 8L, TestEntities.AT);
        ReflectionTestUtils.setField(approve, "id", 501L);
        given(documentVersionRepository.existsById(21L)).willReturn(true);
        given(reviewEventRepository.findByDocumentVersionIdOrderByIdAsc(21L)).willReturn(List.of(approve));
        given(reviewReasonRepository.findByReviewEventIdInOrderByIdAsc(List.of(501L))).willReturn(List.of());

        ReviewHistoryResponse history = service.history(21L);

        assertThat(history.events()).extracting(e -> e.reviewEventId()).containsExactly(501L);
        assertThat(history.reasons()).isEmpty();
    }

    @Test
    void 사건이_없으면_소명_연결을_조회하지_않는다() {
        given(documentVersionRepository.existsById(21L)).willReturn(true);
        given(reviewEventRepository.findByDocumentVersionIdOrderByIdAsc(21L)).willReturn(List.of());

        ReviewHistoryResponse history = service.history(21L);

        assertThat(history.events()).isEmpty();
        verify(reviewReasonRepository, never()).findByReviewEventIdInOrderByIdAsc(any());
    }

    @Test
    void 없는_버전이면_NOT_FOUND() {
        given(documentVersionRepository.existsById(999L)).willReturn(false);

        assertThatThrownBy(() -> service.history(999L)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
    }
}
