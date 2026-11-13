package com.g1_3.cellsure.domain.user;

import static com.g1_3.cellsure.domain.user.UserFixtures.membership;
import static com.g1_3.cellsure.domain.user.UserFixtures.organization;
import static com.g1_3.cellsure.domain.user.UserFixtures.user;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;

import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Limit;

import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.OrganizationResponse;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

@ExtendWith(MockitoExtension.class)
class UserQueryServiceTest {

    static final long PLANNER_ID = 1L;
    static final long MEMBER_ID = 7L;

    @Mock
    AppUserRepository appUserRepository;

    @Mock
    OrganizationRepository organizationRepository;

    @Mock
    OrganizationMemberRepository organizationMemberRepository;

    UserQueryService service;

    @BeforeEach
    void setUp() {
        service = new UserQueryService(appUserRepository, organizationRepository, organizationMemberRepository);
    }

    @Test
    void 내_정보는_사용자와_배정과_배정된_조직을_담는다() {
        givenUser(user(MEMBER_ID, UserRole.ORG_MEMBER, true, 1));
        given(organizationMemberRepository.findByAppUserIdInOrderByIdAsc(List.of(MEMBER_ID)))
                .willReturn(List.of(membership(70L, 2L, MEMBER_ID, MemberResponsibility.PRIMARY, true, 1)));
        given(organizationRepository.findAllById(List.of(2L))).willReturn(List.of(organization(2L)));

        IdentityResponse identity = service.me(MEMBER_ID);

        assertThat(identity.user().appUserId()).isEqualTo(MEMBER_ID);
        assertThat(identity.user().appUserRole()).isEqualTo(UserRole.ORG_MEMBER);
        assertThat(identity.memberships()).singleElement()
                .satisfies(m -> assertThat(m.organizationId()).isEqualTo(2L));
        assertThat(identity.organizations()).extracting(OrganizationResponse::organizationId).containsExactly(2L);
    }

    @Test
    void 해제된_배정은_memberships에만_남고_organizations에는_빠진다() {
        givenUser(user(MEMBER_ID, UserRole.ORG_MEMBER, true, 1));
        given(organizationMemberRepository.findByAppUserIdInOrderByIdAsc(List.of(MEMBER_ID)))
                .willReturn(List.of(
                        membership(70L, 2L, MEMBER_ID, MemberResponsibility.PRIMARY, true, 1),
                        membership(71L, 3L, MEMBER_ID, MemberResponsibility.BACKUP, false, 2)));
        given(organizationRepository.findAllById(List.of(2L, 3L)))
                .willReturn(List.of(organization(2L), organization(3L)));

        IdentityResponse identity = service.me(MEMBER_ID);

        assertThat(identity.memberships()).extracting(m -> m.organizationId()).containsExactly(2L, 3L);
        assertThat(identity.organizations()).extracting(OrganizationResponse::organizationId).containsExactly(2L);
    }

    @Test
    void 사용자_테이블에_없는_로그인_사용자는_UNAUTHENTICATED() {
        given(appUserRepository.findById(MEMBER_ID)).willReturn(Optional.empty());

        assertThatThrownBy(() -> service.me(MEMBER_ID))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UNAUTHENTICATED));
    }

    @Test
    void 비활성_계정은_FORBIDDEN() {
        givenUser(user(MEMBER_ID, UserRole.ORG_MEMBER, false, 1));

        assertThatThrownBy(() -> service.me(MEMBER_ID))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
    }

    @Test
    void 조직_담당자는_사용자_목록을_볼_수_없다() {
        givenUser(user(MEMBER_ID, UserRole.ORG_MEMBER, true, 1));

        assertThatThrownBy(() -> service.listUsers(MEMBER_ID, null, null))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
    }

    @Test
    void 경영기획은_사용자_목록을_커서로_나눠_받는다() {
        givenUser(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        List<AppUser> fetched = List.of(
                user(2L, UserRole.ORG_MEMBER, true, 1),
                user(3L, UserRole.ORG_MEMBER, true, 1),
                user(4L, UserRole.ORG_MEMBER, true, 1));
        given(appUserRepository.findByIdGreaterThanOrderByIdAsc(1L, Limit.of(3))).willReturn(fetched);
        given(organizationMemberRepository.findByAppUserIdInOrderByIdAsc(List.of(2L, 3L))).willReturn(List.of());

        CursorPage<IdentityResponse> page = service.listUsers(PLANNER_ID, 1L, 2);

        assertThat(page.items()).extracting(i -> i.user().appUserId()).containsExactly(2L, 3L);
        assertThat(page.nextCursor()).isEqualTo("3");
    }

    @Test
    void page_size가_1보다_작으면_INVALID_REQUEST() {
        givenUser(user(PLANNER_ID, UserRole.PLANNER, true, 1));

        assertThatThrownBy(() -> service.listUsers(PLANNER_ID, null, 0))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
    }

    @Test
    void 경영기획은_전체_조직을_본다() {
        givenUser(user(PLANNER_ID, UserRole.PLANNER, true, 1));
        given(organizationRepository.findByIdGreaterThanOrderByIdAsc(0L, Limit.unlimited()))
                .willReturn(List.of(organization(2L), organization(3L)));

        CursorPage<OrganizationResponse> page = service.listOrganizations(PLANNER_ID, null, null);

        assertThat(page.items()).extracting(OrganizationResponse::organizationId).containsExactly(2L, 3L);
        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void 조직_담당자는_활성_배정된_자기_조직만_본다() {
        givenUser(user(MEMBER_ID, UserRole.ORG_MEMBER, true, 1));
        given(organizationMemberRepository.findByAppUserIdAndActiveTrue(MEMBER_ID))
                .willReturn(List.of(membership(70L, 2L, MEMBER_ID, MemberResponsibility.BACKUP, true, 1)));
        given(organizationRepository.findByIdInAndIdGreaterThanOrderByIdAsc(List.of(2L), 0L, Limit.unlimited()))
                .willReturn(List.of(organization(2L)));

        CursorPage<OrganizationResponse> page = service.listOrganizations(MEMBER_ID, null, null);

        assertThat(page.items()).extracting(OrganizationResponse::organizationId).containsExactly(2L);
    }

    private void givenUser(AppUser user) {
        given(appUserRepository.findById(user.getId())).willReturn(Optional.of(user));
    }
}
