package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.dto.AuditEventResponse;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest.RecipientRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsResponse;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.service.PingSettingsService;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class PingSettingsServiceTest {

    static final long PLANNER = 8L;
    static final long CYCLE_ID = 4L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-16T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final OffsetDateTime AT = OffsetDateTime.now(CLOCK);
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final JsonNode RULES = JSON.readTree("{\"remind_after_days\":2}");

    @Mock CycleLockGuard cycleLockGuard;
    @Mock UserQueryService userQueryService;
    @Mock GapContextQueryRepository gapContextQueryRepository;
    @Mock PingQueryRepository pingQueryRepository;
    @Mock OrganizationMemberRepository organizationMemberRepository;
    @Mock AuditEventRepository auditEventRepository;
    @Mock GapPolicyService gapPolicyService;

    PingSettingsService service;
    OrganizationMember primary;
    OrganizationMember secondary;

    @BeforeEach
    void setUp() {
        service = new PingSettingsService(userQueryService, gapContextQueryRepository, pingQueryRepository,
                organizationMemberRepository, auditEventRepository, gapPolicyService, CLOCK, cycleLockGuard);
        primary = OrganizationMember.create(5L, 7L, MemberResponsibility.PRIMARY, true, AT.minusDays(3));
        ReflectionTestUtils.setField(primary, "id", 40L);
        secondary = member(41L, 5L, MemberResponsibility.BACKUP, true);
        lenient().when(gapContextQueryRepository.findPolicyForCycle(CYCLE_ID)).thenReturn(Optional.of(policy(1L)));
        lenient().when(pingQueryRepository.findCycleOrganizationIds(CYCLE_ID)).thenReturn(List.of(5L));
        lenient().when(organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(5L)))
                .thenReturn(List.of(primary, secondary));
        lenient().when(gapPolicyService.revisePingRules(PLANNER, RULES)).thenReturn(policy(2L));
    }

    @Test
    void 수신_여부를_바꾸고_Ping_규칙은_새_정책_개정으로_남긴다() {
        PingSettingsResponse response = service.save(CYCLE_ID, PLANNER,
                new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1)), RULES));

        verify(userQueryService).requirePlanner(PLANNER);
        assertThat(primary.isReceivePing()).isFalse();
        verify(gapPolicyService).revisePingRules(PLANNER, RULES);
        assertThat(response.policy().gapPolicyId()).isEqualTo(2L);
        assertThat(response.memberships()).hasSize(2);

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("PING_SETTINGS_UPDATED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo("4");
    }

    /** QA #9, UI-15 (D) 변경 이력: 배정 기록과 함께 갭 기준·Ping 설정 저장 기록을 회차와 관계없이 내려 준다. */
    @Test
    void 변경_이력에_배정_기록과_갭_기준_Ping_설정_저장_기록을_함께_담는다() {
        given(auditEventRepository.findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc("USER_ASSIGNMENT_UPDATED",
                "APP_USER", List.of("7", "141"))).willReturn(List.of(audit("USER_ASSIGNMENT_UPDATED", "APP_USER", "7")));
        given(auditEventRepository.findByActionInOrderByIdAsc(List.of("GAP_POLICY_REVISED", "PING_SETTINGS_UPDATED")))
                .willReturn(List.of(audit("GAP_POLICY_REVISED", "GAP_POLICY", "2"),
                        audit("PING_SETTINGS_UPDATED", "COLLECTION_CYCLE", "3")));

        PingSettingsResponse response = service.settings(CYCLE_ID, PLANNER);

        assertThat(response.auditEvents()).extracting(AuditEventResponse::auditEventAction)
                .containsExactlyInAnyOrder("USER_ASSIGNMENT_UPDATED", "GAP_POLICY_REVISED", "PING_SETTINGS_UPDATED");
    }

    /** 서버 QA #10: 수신자 목록은 지금 배정된 책임 정·부만. 해제된 배정의 변경 이력은 그대로 남긴다. */
    @Test
    void 수신자_목록에는_해제된_배정을_빼고_변경_이력은_남긴다() {
        OrganizationMember released = member(42L, 5L, MemberResponsibility.PRIMARY, false);
        given(organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(5L)))
                .willReturn(List.of(primary, secondary, released));

        PingSettingsResponse response = service.settings(CYCLE_ID, PLANNER);

        assertThat(response.memberships()).extracting(m -> m.organizationMemberId()).containsExactly(40L, 41L);
        verify(auditEventRepository).findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc("USER_ASSIGNMENT_UPDATED",
                "APP_USER", List.of("7", "141", "142"));
    }

    @Test
    void 배정_사용자가_없어도_설정_저장_기록은_내려_준다() {
        given(pingQueryRepository.findCycleOrganizationIds(CYCLE_ID)).willReturn(List.of());
        given(auditEventRepository.findByActionInOrderByIdAsc(List.of("GAP_POLICY_REVISED", "PING_SETTINGS_UPDATED")))
                .willReturn(List.of(audit("GAP_POLICY_REVISED", "GAP_POLICY", "2")));

        PingSettingsResponse response = service.settings(CYCLE_ID, PLANNER);

        assertThat(response.auditEvents()).extracting(AuditEventResponse::auditEventAction)
                .containsExactly("GAP_POLICY_REVISED");
        verify(auditEventRepository, never()).findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc(any(), any(), any());
    }

    private static AuditEvent audit(String action, String targetType, String targetKey) {
        return AuditEvent.record(PLANNER, action, targetType, targetKey, AT);
    }

    /** QA #11(PM 허락): 활성 담당자가 있는 조직은 저장 뒤 최소 1명이 Ping을 받아야 한다. 수신 0명 경고만 하던 11/30 규칙(PR #512)을 바꾼다. */
    @Test
    void 한_조직의_정_부를_모두_끄면_잘못된_요청이고_수신_여부는_바뀌지_않는다() {
        assertThatThrownBy(() -> service.save(CYCLE_ID, PLANNER, new PingSettingsRequest(
                List.of(new RecipientRequest(40L, false, 1), new RecipientRequest(41L, false, 1)), RULES)))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST);
                    assertThat(e.getMessage())
                            .isEqualTo("Ping을 받을 사람이 없는 조직이 있습니다. 조직마다 한 명 이상 수신을 켜 주세요.");
                });
        assertThat(primary.isReceivePing()).isTrue();
        assertThat(secondary.isReceivePing()).isTrue();
        verify(gapPolicyService, never()).revisePingRules(any(Long.class), any());
        verify(auditEventRepository, never()).save(any());
    }

    @Test
    void 정만_받고_부는_끄면_저장한다() {
        service.save(CYCLE_ID, PLANNER, new PingSettingsRequest(
                List.of(new RecipientRequest(40L, true, 1), new RecipientRequest(41L, false, 1)), RULES));

        assertThat(secondary.isReceivePing()).isFalse();
        verify(gapPolicyService).revisePingRules(PLANNER, RULES);
    }

    @Test
    void 활성_담당자가_없는_조직은_검사하지_않는다() {
        OrganizationMember inactive = member(50L, 6L, MemberResponsibility.PRIMARY, false);
        ReflectionTestUtils.setField(inactive, "receivePing", false);
        given(pingQueryRepository.findCycleOrganizationIds(CYCLE_ID)).willReturn(List.of(5L, 6L));
        given(organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(5L, 6L)))
                .willReturn(List.of(primary, secondary, inactive));

        service.save(CYCLE_ID, PLANNER, new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1)), RULES));

        verify(gapPolicyService).revisePingRules(PLANNER, RULES);
    }

    @Test
    void 비활성_배정만_받고_활성_담당자는_모두_끄면_잘못된_요청이다() {
        OrganizationMember inactive = member(42L, 5L, MemberResponsibility.PRIMARY, false);
        given(organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(5L)))
                .willReturn(List.of(primary, secondary, inactive));

        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1),
                new RecipientRequest(41L, false, 1), new RecipientRequest(42L, true, 1)), RULES),
                ErrorCode.INVALID_REQUEST);
    }

    private static OrganizationMember member(long id, long organizationId, MemberResponsibility responsibility,
            boolean active) {
        OrganizationMember member = OrganizationMember.create(organizationId, id + 100, responsibility, active,
                AT.minusDays(3));
        ReflectionTestUtils.setField(member, "id", id);
        return member;
    }

    @Test
    void 화면이_읽은_row_version이_다르면_충돌이고_정책은_저장하지_않는다() {
        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 2)), RULES),
                ErrorCode.CONFLICT);
    }

    @Test
    void 회차_조직의_담당자가_아니면_잘못된_요청이다() {
        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(99L, false, 1)), RULES),
                ErrorCode.INVALID_REQUEST);
    }

    @Test
    void Ping_규칙이_객체가_아니거나_수신자_값이_빠지면_잘못된_요청이다() {
        assertRejected(new PingSettingsRequest(List.of(), JSON.readTree("3")), ErrorCode.INVALID_REQUEST);
        assertRejected(new PingSettingsRequest(null, RULES), ErrorCode.INVALID_REQUEST);
        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(40L, null, 1)), RULES),
                ErrorCode.INVALID_REQUEST);
        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1),
                new RecipientRequest(40L, true, 1)), RULES), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 리마인드_일수_형식이_틀리면_잘못된_요청이고_정책은_저장하지_않는다() {
        assertRejected(new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1)),
                JSON.readTree("{\"remind_before_due_days\": [3, 3]}")), ErrorCode.INVALID_REQUEST);
        assertThat(primary.isReceivePing()).isTrue();
    }

    @Test
    void 없는_회차면_404다() {
        given(gapContextQueryRepository.findPolicyForCycle(CYCLE_ID)).willReturn(Optional.empty());

        assertRejected(new PingSettingsRequest(List.of(), RULES), ErrorCode.NOT_FOUND);
    }

    @Test
    void 경영기획이_아니면_설정을_읽거나_저장할_수_없고_아무것도_바꾸지_않는다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(userQueryService).requirePlanner(7L);

        assertThatThrownBy(() -> service.settings(CYCLE_ID, 7L)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        assertThatThrownBy(() -> service.save(CYCLE_ID, 7L,
                new PingSettingsRequest(List.of(new RecipientRequest(40L, false, 1)), RULES)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        assertThat(primary.isReceivePing()).isTrue();
        verifyNoInteractions(gapPolicyService, auditEventRepository);
    }

    private void assertRejected(PingSettingsRequest request, ErrorCode code) {
        assertThatThrownBy(() -> service.save(CYCLE_ID, PLANNER, request))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(code));
        verify(gapPolicyService, never()).revisePingRules(any(Long.class), any());
    }

    static GapPolicyResponse policy(long id) {
        return new GapPolicyResponse(id, (int) id, new BigDecimal("0.1"), null, "AND", JSON.readTree("{}"), RULES,
                PLANNER, AT);
    }
}
