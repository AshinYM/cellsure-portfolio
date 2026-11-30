package com.g1_3.cellsure.domain.reason;

import static com.g1_3.cellsure.domain.gap.entity.ComparisonKind.PREVIOUS_VS_CURRENT;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.cell;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.ledger;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.member;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.reason;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.revision;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.user;
import static com.g1_3.cellsure.domain.reason.ReasonFixtures.version;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.service.LedgerLocks;
import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.reason.dto.PlanningRevisionRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonCellQueryRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.service.ReviewStages;
import com.g1_3.cellsure.domain.version.service.ReviewStages.Stage;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class ReasonServiceTest {

    static final long VERSION_ID = 23L;
    static final long LEDGER_ID = 10L;
    static final long ORG_ID = 5L;
    static final long WRITER = 7L;
    static final long PLANNER = 8L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock CycleLockGuard cycleLockGuard;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock LedgerRepository ledgerRepository;
    @Mock GapReasonRepository gapReasonRepository;
    @Mock ReasonRevisionRepository reasonRevisionRepository;
    @Mock ReasonGapRepository reasonGapRepository;
    @Mock ReasonCellQueryRepository reasonCellQueryRepository;
    @Mock ReasonViewAssembler reasonViewAssembler;
    @Mock UserQueryService userQueryService;
    @Mock OrganizationMemberRepository organizationMemberRepository;
    @Mock AuditEventRepository auditEventRepository;
    @Mock ReviewStages reviewStages;

    ReasonService service;
    DocumentVersion version;

    @BeforeEach
    void setUp() {
        service = new ReasonService(documentVersionRepository, ledgerRepository, gapReasonRepository,
                reasonRevisionRepository, reasonGapRepository, reasonCellQueryRepository, reasonViewAssembler,
                userQueryService, organizationMemberRepository, auditEventRepository, reviewStages, CLOCK, cycleLockGuard, new LedgerLocks(documentVersionRepository, ledgerRepository));
        version = version(VERSION_ID, LEDGER_ID, WorkflowStatus.PENDING_REVIEW);
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
        lenient().when(documentVersionRepository.findLedgerIdById(VERSION_ID)).thenReturn(Optional.of(LEDGER_ID));
        lenient().when(ledgerRepository.findByIdForUpdate(LEDGER_ID)).thenReturn(Optional.of(ledger(LEDGER_ID, ORG_ID)));
        lenient().when(ledgerRepository.findById(LEDGER_ID)).thenReturn(Optional.of(ledger(LEDGER_ID, ORG_ID)));
        lenient().when(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).thenReturn("FULL_REVIEW");
        lenient().when(userQueryService.requireActiveUser(WRITER)).thenReturn(user(WRITER, UserRole.ORG_MEMBER));
        lenient().when(organizationMemberRepository.existsByAppUserIdAndOrganizationIdAndActiveTrue(WRITER, ORG_ID))
                .thenReturn(true);
        lenient().when(reasonCellQueryRepository.findCells(anyList())).thenReturn(List.of(
                cell(301, VERSION_ID, PREVIOUS_VS_CURRENT, true, "25000", "광고비"),
                cell(302, VERSION_ID, PREVIOUS_VS_CURRENT, true, "-30000", "인건비")));
        lenient().when(reviewStages.stageOf(version)).thenReturn(Stage.REASON_PENDING);
        lenient().when(reasonViewAssembler.linkedCellIds(anyList())).thenReturn(Set.of());
        lenient().when(reasonViewAssembler.views(anyList()))
                .thenReturn(List.of(new ReasonView(null, List.of(), List.of(), List.of())));
        lenient().when(gapReasonRepository.save(any())).thenAnswer(invocation -> withId(invocation.getArgument(0), 900L));
        lenient().when(reasonRevisionRepository.save(any()))
                .thenAnswer(invocation -> withId(invocation.getArgument(0), 950L));
    }

    @Test
    void 선택한_갭_셀을_묶어_소명_첫_원문_개정과_연결을_저장하고_감사_기록을_남긴다() {
        service.create(VERSION_ID, WRITER, new ReasonRequest("캠페인 집행 시점 변경", List.of(301L, 302L)));

        ArgumentCaptor<GapReason> reason = ArgumentCaptor.forClass(GapReason.class);
        verify(gapReasonRepository).save(reason.capture());
        assertThat(reason.getValue().getDocumentVersionId()).isEqualTo(VERSION_ID);
        assertThat(reason.getValue().getAppUserId()).isEqualTo(WRITER);

        ArgumentCaptor<ReasonRevision> revision = ArgumentCaptor.forClass(ReasonRevision.class);
        verify(reasonRevisionRepository).save(revision.capture());
        assertThat(revision.getValue().getGapReasonId()).isEqualTo(900L);
        assertThat(revision.getValue().getRevisionNo()).isEqualTo(1);
        assertThat(revision.getValue().getReasonKind()).isEqualTo(ReasonKind.ORIGINAL);
        assertThat(revision.getValue().getBasedOnReasonRevisionId()).isNull();
        assertThat(revision.getValue().getRowVersion()).isEqualTo(1);

        assertThat(savedLinks()).extracting(ReasonGap::getReasonRevisionId, ReasonGap::getGapCellId)
                .containsExactly(org.assertj.core.groups.Tuple.tuple(950L, 301L),
                        org.assertj.core.groups.Tuple.tuple(950L, 302L));

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("GAP_REASON_CREATED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo("900");
    }

    @Test
    void 개정은_묶음_안의_다음_번호로_저장하고_자기_소명의_기존_연결은_다중_소명으로_보지_않는다() {
        GapReason own = reason(900L, VERSION_ID);
        GapReason other = reason(901L, VERSION_ID);
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(own));
        given(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID)).willReturn(List.of(own, other));
        given(reasonViewAssembler.linkedCellIds(List.of(other))).willReturn(Set.of(399L));
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(List.of(900L)))
                .willReturn(List.of(revision(950L, 900L, 1, ReasonKind.ORIGINAL),
                        revision(951L, 900L, 2, ReasonKind.PLANNING)));

        service.revise(900L, WRITER, new ReasonRequest("집행 시점 변경(보완)", List.of(301L)));

        ArgumentCaptor<ReasonRevision> revision = ArgumentCaptor.forClass(ReasonRevision.class);
        verify(reasonRevisionRepository).save(revision.capture());
        assertThat(revision.getValue().getRevisionNo()).isEqualTo(3);
        assertThat(revision.getValue().getContent()).isEqualTo("집행 시점 변경(보완)");
        assertThat(savedLinks()).extracting(ReasonGap::getGapCellId).containsExactly(301L);
        verify(reasonViewAssembler).linkedCellIds(List.of(other));
    }

    @Test
    void 다른_소명에_연결된_셀은_다중_소명_미결이라_DECISION_REQUIRED다() {
        given(reasonViewAssembler.linkedCellIds(anyList())).willReturn(Set.of(302L));

        assertRejected(new ReasonRequest("사유", List.of(301L, 302L)), ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 기준을_넘지_않은_셀_연결은_미결이라_DECISION_REQUIRED다() {
        given(reasonCellQueryRepository.findCells(anyList()))
                .willReturn(List.of(cell(301, VERSION_ID, PREVIOUS_VS_CURRENT, false, "100", "광고비")));

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.DECISION_REQUIRED);
    }

    @Test
    void 다른_버전이나_없는_갭_셀은_INVALID_REQUEST다() {
        given(reasonCellQueryRepository.findCells(anyList()))
                .willReturn(List.of(cell(301, 99L, PREVIOUS_VS_CURRENT, true, "25000", "광고비")));

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.INVALID_REQUEST);
        assertRejected(new ReasonRequest("사유", List.of(777L)), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 내용이_비었거나_셀이_없거나_중복이면_INVALID_REQUEST다() {
        assertRejected(new ReasonRequest(" ", List.of(301L)), ErrorCode.INVALID_REQUEST);
        assertRejected(new ReasonRequest("사유", List.of()), ErrorCode.INVALID_REQUEST);
        assertRejected(new ReasonRequest("사유", List.of(301L, 301L)), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 소명은_2000자까지_저장하고_2001자는_INVALID_REQUEST다() {
        service.create(VERSION_ID, WRITER, new ReasonRequest("가".repeat(2000), List.of(301L)));
        verify(reasonRevisionRepository).save(any());

        assertThatThrownBy(() -> service.create(VERSION_ID, WRITER,
                new ReasonRequest("가".repeat(2001), List.of(301L))))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
    }

    @Test
    void 소명_글자_수는_이모지도_한_글자로_센다() {
        service.create(VERSION_ID, WRITER, new ReasonRequest("😀".repeat(2000), List.of(301L)));

        verify(reasonRevisionRepository).save(any());
    }

    @Test
    void 조직_소명은_소명_전에만_쓰고_검토_요청_뒤에는_CONFLICT다() {
        given(reviewStages.stageOf(version)).willReturn(Stage.IN_QUEUE);
        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.CONFLICT);

        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(reason(900L, VERSION_ID)));
        assertThatThrownBy(() -> service.revise(900L, WRITER, new ReasonRequest("사유", List.of(301L))))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        verify(reasonRevisionRepository, never()).save(any());
    }

    @Test
    void 갭_계산_전이면_소명을_쓸_수_없다() {
        given(reviewStages.stageOf(version)).willReturn(Stage.GAPS_NOT_READY);

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.CONFLICT);
    }

    @Test
    void 제출_조직_담당자가_아니면_FORBIDDEN이다() {
        given(organizationMemberRepository.existsByAppUserIdAndOrganizationIdAndActiveTrue(WRITER, ORG_ID)).willReturn(false);

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.FORBIDDEN);
    }

    @Test
    void 검토_대기가_아닌_버전은_CONFLICT다() {
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.SUPERSEDED);

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.CONFLICT);
    }

    @Test
    void 제출_대상의_최신_반려본은_소명을_고칠_수_있다() {
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        given(reviewStages.isResubmittable(version)).willReturn(true);
        GapReason own = reason(900L, VERSION_ID);
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(own));
        given(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID)).willReturn(List.of(own));
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(List.of(900L)))
                .willReturn(List.of(revision(950L, 900L, 1, ReasonKind.ORIGINAL)));

        service.revise(900L, WRITER, new ReasonRequest("반려 사유를 반영한 보완", List.of(301L)));

        ArgumentCaptor<ReasonRevision> revision = ArgumentCaptor.forClass(ReasonRevision.class);
        verify(reasonRevisionRepository).save(revision.capture());
        assertThat(revision.getValue().getRevisionNo()).isEqualTo(2);
        assertThat(revision.getValue().getContent()).isEqualTo("반려 사유를 반영한 보완");
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.REJECTED);
    }

    @Test
    void 최신이_아닌_반려본이나_대체됨_버전의_소명은_고칠_수_없다() {
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(reason(900L, VERSION_ID)));
        for (WorkflowStatus status : List.of(WorkflowStatus.REJECTED, WorkflowStatus.SUPERSEDED)) {
            ReflectionTestUtils.setField(version, "workflowStatus", status);
            lenient().when(reviewStages.isResubmittable(version)).thenReturn(false);

            assertThatThrownBy(() -> service.revise(900L, WRITER, new ReasonRequest("사유", List.of(301L))))
                    .isInstanceOfSatisfying(BusinessException.class,
                            e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        }
        verify(reasonRevisionRepository, never()).save(any());
    }

    @Test
    void 제출_대상의_최신_반려본에는_새_소명을_쓸_수_있다() {
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        given(reviewStages.isResubmittable(version)).willReturn(true);

        service.create(VERSION_ID, WRITER, new ReasonRequest("따로 소명하라는 반려에 따른 분리", List.of(302L)));

        ArgumentCaptor<ReasonRevision> revision = ArgumentCaptor.forClass(ReasonRevision.class);
        verify(reasonRevisionRepository).save(revision.capture());
        assertThat(revision.getValue().getRevisionNo()).isEqualTo(1);
        assertThat(savedLinks()).extracting(ReasonGap::getGapCellId).containsExactly(302L);
        assertThat(version.getWorkflowStatus()).isEqualTo(WorkflowStatus.REJECTED);
    }

    @Test
    void 소명할_갭이_없거나_최신이_아닌_반려본에는_새_소명을_쓸_수_없다() {
        // 기준 초과 갭 0건 반려본·반려된 기준선·최신 아닌 반려본은 모두 isResubmittable이 false다(ReviewStagesTest)
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        lenient().when(reviewStages.isResubmittable(version)).thenReturn(false);

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.CONFLICT);
    }

    @Test
    void 반려본에는_정리본을_쓰지_않는다() {
        ReflectionTestUtils.setField(version, "workflowStatus", WorkflowStatus.REJECTED);
        lenient().when(reviewStages.isResubmittable(version)).thenReturn(true);
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(reason(900L, VERSION_ID)));

        assertPlanningRejected(new PlanningRevisionRequest(950L, "정리"), ErrorCode.CONFLICT);
    }

    @Test
    void 첨부2_3에는_소명을_쓰지_않는다() {
        given(ledgerRepository.findTemplateWorkflowScope(LEDGER_ID)).willReturn("PARSE_ONLY");

        assertRejected(new ReasonRequest("사유", List.of(301L)), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 조회는_경영기획이면_조직과_관계없이_되고_다른_조직_담당자는_FORBIDDEN이다() {
        given(userQueryService.requireActiveUser(8L)).willReturn(user(8L, UserRole.PLANNER));
        given(userQueryService.requireActiveUser(9L)).willReturn(user(9L, UserRole.ORG_MEMBER));
        given(gapReasonRepository.findByDocumentVersionIdOrderByIdAsc(VERSION_ID))
                .willReturn(List.of(reason(900L, VERSION_ID)));

        assertThat(service.list(VERSION_ID, 8L)).hasSize(1);
        assertThatThrownBy(() -> service.list(VERSION_ID, 9L))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
    }

    @Test
    void 정리본은_원문을_가리키는_별도_개정으로_저장하고_셀_연결은_만들지_않는다() {
        givenReasonWithRevisions(revision(950L, 900L, 1, ReasonKind.ORIGINAL));

        service.addPlanningRevision(900L, PLANNER, new PlanningRevisionRequest(950L, "집행 시점 이동(정리)"));

        ArgumentCaptor<ReasonRevision> revision = ArgumentCaptor.forClass(ReasonRevision.class);
        verify(reasonRevisionRepository).save(revision.capture());
        assertThat(revision.getValue().getReasonKind()).isEqualTo(ReasonKind.PLANNING);
        assertThat(revision.getValue().getBasedOnReasonRevisionId()).isEqualTo(950L);
        assertThat(revision.getValue().getRevisionNo()).isEqualTo(2);
        assertThat(revision.getValue().getAppUserId()).isEqualTo(PLANNER);
        verify(reasonGapRepository, never()).saveAll(anyList());
        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("GAP_REASON_PLANNING_REVISED");
    }

    @Test
    void 불러온_뒤_담당자가_원문을_고쳤으면_정리본은_CONFLICT() {
        givenReasonWithRevisions(revision(950L, 900L, 1, ReasonKind.ORIGINAL),
                revision(951L, 900L, 2, ReasonKind.ORIGINAL));

        assertPlanningRejected(new PlanningRevisionRequest(950L, "정리"), ErrorCode.CONFLICT);
    }

    @Test
    void 정리본의_참고_개정이_이_소명의_원문이_아니면_INVALID_REQUEST() {
        givenReasonWithRevisions(revision(950L, 900L, 1, ReasonKind.ORIGINAL),
                revision(951L, 900L, 2, ReasonKind.PLANNING));

        assertPlanningRejected(new PlanningRevisionRequest(951L, "정리"), ErrorCode.INVALID_REQUEST);
        assertPlanningRejected(new PlanningRevisionRequest(777L, "정리"), ErrorCode.INVALID_REQUEST);
        assertPlanningRejected(new PlanningRevisionRequest(950L, " "), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 정리본이_2001자면_INVALID_REQUEST다() {
        assertPlanningRejected(new PlanningRevisionRequest(950L, "가".repeat(2001)), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 정리본은_검토_요청_전인_소명_전_버전에는_쓸_수_없다() {
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(reason(900L, VERSION_ID)));

        assertPlanningRejected(new PlanningRevisionRequest(950L, "정리"), ErrorCode.CONFLICT);
    }

    @Test
    void 정리본은_경영기획만_쓴다() {
        given(userQueryService.requirePlanner(WRITER)).willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        assertThatThrownBy(() -> service.addPlanningRevision(900L, WRITER, new PlanningRevisionRequest(950L, "정리")))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        verify(reasonRevisionRepository, never()).save(any());
    }

    private void givenReasonWithRevisions(ReasonRevision... revisions) {
        lenient().when(reviewStages.stageOf(version)).thenReturn(Stage.IN_QUEUE);
        given(gapReasonRepository.findById(900L)).willReturn(Optional.of(reason(900L, VERSION_ID)));
        given(reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(List.of(900L)))
                .willReturn(List.of(revisions));
    }

    private void assertPlanningRejected(PlanningRevisionRequest request, ErrorCode code) {
        assertThatThrownBy(() -> service.addPlanningRevision(900L, PLANNER, request))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(code));
        verify(reasonRevisionRepository, never()).save(any());
        verify(auditEventRepository, never()).save(any());
    }

    private void assertRejected(ReasonRequest request, ErrorCode code) {
        assertThatThrownBy(() -> service.create(VERSION_ID, WRITER, request))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(code));
        verify(gapReasonRepository, never()).save(any());
        verify(reasonGapRepository, never()).saveAll(anyList());
        verify(auditEventRepository, never()).save(any());
    }

    @SuppressWarnings("unchecked")
    private List<ReasonGap> savedLinks() {
        ArgumentCaptor<List<ReasonGap>> links = ArgumentCaptor.forClass(List.class);
        verify(reasonGapRepository).saveAll(links.capture());
        return links.getValue();
    }

    private static <T> T withId(T entity, long id) {
        ReflectionTestUtils.setField(entity, "id", id);
        return entity;
    }
}
