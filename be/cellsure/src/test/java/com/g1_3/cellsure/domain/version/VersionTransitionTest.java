package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/** 모든 상태 전이가 판단 사건을 남기고, 허용되지 않은 전이는 상태를 바꾸지 않는지 확인한다(WBS 4.7.2). */
class VersionTransitionTest {

    static final long VERSION_ID = 21L;
    static final long ACTOR_ID = 8L;
    static final OffsetDateTime LATER = TestEntities.AT.plusHours(1);

    @Test
    void 승인은_검토_대기에서_승인으로_사건을_남긴다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);

        ReviewEvent event = version.approve(40L, 500L, ACTOR_ID, LATER);

        assertEvent(event, ReviewAction.APPROVE, WorkflowStatus.PENDING_REVIEW, WorkflowStatus.APPROVED);
        assertThat(event.getParseRunId()).isEqualTo(40L);
        assertThat(event.getPreviousApprovalReviewEventId()).isEqualTo(500L);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.APPROVED);
        assertThat(version.getUpdatedAt()).isEqualTo(LATER);
    }

    @Test
    void 반려는_사유와_함께_사건을_남긴다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);

        ReviewEvent event = version.reject(40L, "4월 외주용역비 근거 부족", ACTOR_ID, LATER);

        assertEvent(event, ReviewAction.REJECT, WorkflowStatus.PENDING_REVIEW, WorkflowStatus.REJECTED);
        assertThat(event.getReviewComment()).isEqualTo("4월 외주용역비 근거 부족");
    }

    @Test
    void 반려_사유가_비면_INVALID_REQUEST이고_상태는_그대로다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);

        assertRejected(() -> version.reject(40L, " ", ACTOR_ID, LATER), ErrorCode.INVALID_REQUEST);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
    }

    @Test
    void 철회는_승인_바로_이전_상태로_되돌리고_철회_대상을_남긴다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);
        ReviewEvent approval = version.approve(40L, null, ACTOR_ID, LATER);
        ReflectionTestUtils.setField(approval, "id", 501L);

        ReviewEvent revoke = version.revoke(approval, null, 9L, LATER.plusHours(1));

        assertEvent(revoke, ReviewAction.REVOKE, WorkflowStatus.APPROVED, WorkflowStatus.PENDING_REVIEW);
        assertThat(revoke.getRevokedReviewEventId()).isEqualTo(501L);
        assertThat(revoke.getParseRunId()).isEqualTo(40L);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
    }

    @Test
    void 다른_버전의_승인은_철회할_수_없다() {
        DocumentVersion other = TestEntities.version(99L, 10L, 1, WorkflowStatus.PENDING_REVIEW, 7L);
        ReviewEvent othersApproval = other.approve(41L, null, ACTOR_ID, LATER);
        DocumentVersion version = version(WorkflowStatus.APPROVED);

        assertRejected(() -> version.revoke(othersApproval, null, ACTOR_ID, LATER), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 대체는_검토_대기에서_대체됨으로_새_버전을_연결한다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);

        ReviewEvent event = version.supersede(30L, 7L, LATER);

        assertEvent(event, ReviewAction.SUPERSEDE, WorkflowStatus.PENDING_REVIEW, WorkflowStatus.SUPERSEDED);
        assertThat(event.getParseRunId()).isNull();
        assertThat(version.getSupersededByDocumentVersionId()).isEqualTo(30L);
    }

    @ParameterizedTest
    @EnumSource(value = WorkflowStatus.class, names = "PENDING_REVIEW", mode = EnumSource.Mode.EXCLUDE)
    void 검토_대기가_아니면_승인_반려_대체는_CONFLICT이고_상태는_그대로다(WorkflowStatus status) {
        DocumentVersion version = version(status);

        assertRejected(() -> version.approve(40L, null, ACTOR_ID, LATER), ErrorCode.CONFLICT);
        assertRejected(() -> version.reject(40L, "사유", ACTOR_ID, LATER), ErrorCode.CONFLICT);
        assertRejected(() -> version.supersede(30L, ACTOR_ID, LATER), ErrorCode.CONFLICT);
        assertThat(version.getWorkflowStatus()).isEqualTo(status);
        assertThat(version.getSupersededByDocumentVersionId()).isNull();
    }

    @Test
    void 승인이_아닌_버전은_철회할_수_없다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);
        ReviewEvent approval = version(WorkflowStatus.PENDING_REVIEW).approve(40L, null, ACTOR_ID, LATER);

        assertRejected(() -> version.revoke(approval, null, ACTOR_ID, LATER), ErrorCode.CONFLICT);
    }

    @Test
    void 첨부2_3처럼_상태가_없는_버전은_어떤_전이도_할_수_없다() {
        DocumentVersion version = version(null);

        assertRejected(() -> version.approve(40L, null, ACTOR_ID, LATER), ErrorCode.CONFLICT);
        assertRejected(() -> version.supersede(30L, ACTOR_ID, LATER), ErrorCode.CONFLICT);
        assertThat(version.getWorkflowStatus()).isNull();
    }

    @Test
    void 소명_제출은_검토_대기에서만_하고_상태를_그대로_둔다() {
        DocumentVersion version = version(WorkflowStatus.PENDING_REVIEW);

        ReviewEvent event = version.submit(61L, 7L, TestEntities.AT);

        assertEvent(event, ReviewAction.SUBMIT, WorkflowStatus.PENDING_REVIEW, WorkflowStatus.PENDING_REVIEW);
        assertThat(event.getParseRunId()).isEqualTo(61L);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
        for (WorkflowStatus status : List.of(WorkflowStatus.APPROVED, WorkflowStatus.SUPERSEDED)) {
            assertThat(ReviewAction.SUBMIT.allowsFrom(status)).isFalse();
        }
    }

    @Test
    void 반려본의_검토_재요청은_같은_버전을_검토_대기로_되돌린다() {
        DocumentVersion version = version(WorkflowStatus.REJECTED);

        ReviewEvent event = version.submit(61L, 7L, TestEntities.AT);

        assertEvent(event, ReviewAction.SUBMIT, WorkflowStatus.REJECTED, WorkflowStatus.PENDING_REVIEW);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.PENDING_REVIEW);
    }

    @Test
    void 재요청한_버전은_경영기획이_다시_승인하거나_반려할_수_있다() {
        DocumentVersion approvable = version(WorkflowStatus.REJECTED);
        approvable.submit(61L, 7L, TestEntities.AT);
        assertEvent(approvable.approve(61L, null, ACTOR_ID, LATER), ReviewAction.APPROVE,
                WorkflowStatus.PENDING_REVIEW, WorkflowStatus.APPROVED);

        DocumentVersion rejectable = version(WorkflowStatus.REJECTED);
        rejectable.submit(61L, 7L, TestEntities.AT);
        assertEvent(rejectable.reject(61L, "근거 부족", ACTOR_ID, LATER), ReviewAction.REJECT,
                WorkflowStatus.PENDING_REVIEW, WorkflowStatus.REJECTED);
    }

    private static DocumentVersion version(WorkflowStatus status) {
        return TestEntities.version(VERSION_ID, 10L, 1, status, 7L);
    }

    private static void assertEvent(ReviewEvent event, ReviewAction action, WorkflowStatus from, WorkflowStatus to) {
        assertThat(event.getDocumentVersionId()).isEqualTo(VERSION_ID);
        assertThat(event.getAction()).isEqualTo(action);
        assertThat(event.getFromStatus()).isEqualTo(from);
        assertThat(event.getToStatus()).isEqualTo(to);
        assertThat(event.getActedAt()).isNotNull();
        assertThat(event.getAppUserId()).isNotNull();
    }

    private static void assertRejected(org.assertj.core.api.ThrowableAssert.ThrowingCallable call,
            ErrorCode expected) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
