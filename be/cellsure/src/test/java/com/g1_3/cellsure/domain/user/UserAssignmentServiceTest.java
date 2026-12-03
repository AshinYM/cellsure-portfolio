package com.g1_3.cellsure.domain.user;

import static com.g1_3.cellsure.domain.user.UserFixtures.membership;
import static com.g1_3.cellsure.domain.user.UserFixtures.organization;
import static com.g1_3.cellsure.domain.user.UserFixtures.user;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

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

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationRepository;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class UserAssignmentServiceTest {

    static final long PLANNER_ID = 1L;
    static final long TARGET_ID = 7L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-12T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @Mock
    AppUserRepository appUserRepository;

    @Mock
    OrganizationRepository organizationRepository;

    @Mock
    OrganizationMemberRepository organizationMemberRepository;

    @Mock
    AuditEventRepository auditEventRepository;

    UserAssignmentService service;

    @BeforeEach
    void setUp() {
        UserQueryService userQueryService =
                new UserQueryService(appUserRepository, organizationRepository, organizationMemberRepository);
        service = new UserAssignmentService(userQueryService, appUserRepository, organizationRepository,
                organizationMemberRepository, auditEventRepository, CLOCK);
        lenient().when(organizationMemberRepository.save(any())).thenAnswer(invocation -> invocation.getArgument(0));
        lenient().when(auditEventRepository.save(any())).thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    void 경영기획이_아니면_FORBIDDEN() {
        givenActor(user(PLANNER_ID, UserRole.ORG_MEMBER, true, 1));

        assertError(request(UserRole.PLANNER, 1, List.of()), ErrorCode.FORBIDDEN);
        verify(auditEventRepository, never()).save(any());
    }

    @Test
    void 필수값이_빠지면_INVALID_REQUEST() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));

        assertError(request(null, 1, List.of()), ErrorCode.INVALID_REQUEST);
        assertError(request(UserRole.PLANNER, 1, List.of(new MembershipAssignment(2L, null, true, null))),
                ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 같은_조직이_두번_오면_INVALID_REQUEST() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        MembershipAssignment a = new MembershipAssignment(2L, MemberResponsibility.PRIMARY, true, null);

        assertError(request(UserRole.ORG_MEMBER, 1, List.of(a, a)), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 없는_사용자면_NOT_FOUND() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        given(appUserRepository.findByIdForUpdate(TARGET_ID)).willReturn(Optional.empty());

        assertError(request(UserRole.ORG_MEMBER, 1, List.of()), ErrorCode.NOT_FOUND);
    }

    @Test
    void 사용자_row_version이_다르면_CONFLICT() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        givenTarget(user(TARGET_ID, UserRole.ORG_MEMBER, true, 3));

        assertError(request(UserRole.PLANNER, 2, List.of()), ErrorCode.CONFLICT);
    }

    @Test
    void 없는_조직이면_NOT_FOUND() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        givenTarget(user(TARGET_ID, UserRole.ORG_MEMBER, true, 3));
        given(organizationRepository.findAllByIdForUpdate(any())).willReturn(List.of());

        assertError(request(UserRole.ORG_MEMBER, 3, List.of(
                new MembershipAssignment(99L, MemberResponsibility.PRIMARY, true, null))), ErrorCode.NOT_FOUND);
    }

    @Test
    void 역할을_바꾸고_새_배정을_추가하고_감사_기록을_남긴다() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        AppUser target = givenTarget(user(TARGET_ID, UserRole.ORG_MEMBER, true, 3));
        given(organizationRepository.findAllByIdForUpdate(any())).willReturn(List.of(organization(2L)));
        given(organizationMemberRepository.findByAppUserIdOrderByIdAsc(TARGET_ID)).willReturn(List.of());

        service.assign(PLANNER_ID, TARGET_ID, request(UserRole.PLANNER, 3, List.of(
                new MembershipAssignment(2L, MemberResponsibility.PRIMARY, true, null))));

        assertThat(target.getRole()).isEqualTo(UserRole.PLANNER);
        assertThat(target.getUpdatedAt()).isEqualTo(OffsetDateTime.now(CLOCK));

        ArgumentCaptor<OrganizationMember> saved = ArgumentCaptor.forClass(OrganizationMember.class);
        verify(organizationMemberRepository).save(saved.capture());
        assertThat(saved.getValue().getOrganizationId()).isEqualTo(2L);
        assertThat(saved.getValue().getAppUserId()).isEqualTo(TARGET_ID);
        assertThat(saved.getValue().getResponsibility()).isEqualTo(MemberResponsibility.PRIMARY);
        assertThat(saved.getValue().isActive()).isTrue();
        assertThat(saved.getValue().getAssignedAt()).isEqualTo(OffsetDateTime.now(CLOCK));

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAppUserId()).isEqualTo(PLANNER_ID);
        assertThat(audit.getValue().getTargetType()).isEqualTo("APP_USER");
        assertThat(audit.getValue().getTargetKey()).isEqualTo("7");
        assertThat(audit.getValue().getOccurredAt()).isEqualTo(OffsetDateTime.now(CLOCK));
    }

    @Test
    void 해제는_active_false로_하고_입력에_없는_기존_배정은_그대로_둔다() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        givenTarget(user(TARGET_ID, UserRole.ORG_MEMBER, true, 3));
        OrganizationMember org2 = membership(70L, 2L, TARGET_ID, MemberResponsibility.PRIMARY, true, 4);
        OrganizationMember org3 = membership(71L, 3L, TARGET_ID, MemberResponsibility.BACKUP, true, 1);
        given(organizationRepository.findAllByIdForUpdate(any())).willReturn(List.of(organization(2L)));
        given(organizationMemberRepository.findByAppUserIdOrderByIdAsc(TARGET_ID)).willReturn(List.of(org2, org3));

        service.assign(PLANNER_ID, TARGET_ID, request(UserRole.ORG_MEMBER, 3, List.of(
                new MembershipAssignment(2L, MemberResponsibility.PRIMARY, false, 4))));

        assertThat(org2.isActive()).isFalse();
        assertThat(org2.getUpdatedAt()).isEqualTo(OffsetDateTime.now(CLOCK));
        assertThat(org3.isActive()).isTrue();
        assertThat(org3.getUpdatedAt()).isEqualTo(UserFixtures.AT);
        verify(organizationMemberRepository, never()).save(any());
        verify(organizationMemberRepository, never()).delete(any());
    }

    @Test
    void 기존_배정의_row_version이_없거나_다르면_CONFLICT() {
        givenActor(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        givenTarget(user(TARGET_ID, UserRole.ORG_MEMBER, true, 3));
        given(organizationRepository.findAllByIdForUpdate(any())).willReturn(List.of(organization(2L)));
        given(organizationMemberRepository.findByAppUserIdOrderByIdAsc(TARGET_ID))
                .willReturn(List.of(membership(70L, 2L, TARGET_ID, MemberResponsibility.PRIMARY, true, 4)));

        assertError(request(UserRole.ORG_MEMBER, 3, List.of(
                new MembershipAssignment(2L, MemberResponsibility.BACKUP, true, null))), ErrorCode.CONFLICT);
        assertError(request(UserRole.ORG_MEMBER, 3, List.of(
                new MembershipAssignment(2L, MemberResponsibility.BACKUP, true, 3))), ErrorCode.CONFLICT);
    }

    private void givenActor(AppUser actor) {
        given(appUserRepository.findById(actor.getId())).willReturn(Optional.of(actor));
    }

    private AppUser givenTarget(AppUser target) {
        given(appUserRepository.findByIdForUpdate(target.getId())).willReturn(Optional.of(target));
        return target;
    }

    private void assertError(UserAssignmentRequest request, ErrorCode expected) {
        assertThatThrownBy(() -> service.assign(PLANNER_ID, TARGET_ID, request))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }

    private static UserAssignmentRequest request(UserRole role, Integer rowVersion,
            List<MembershipAssignment> memberships) {
        return new UserAssignmentRequest(role, rowVersion, memberships);
    }
}
