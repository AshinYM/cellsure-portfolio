package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

class VersionAccessServiceTest {

    static final long PLANNER_ID = 1L;
    static final long MEMBER_ID = 2L;
    static final long OWN_ORG = 10L;
    static final long OTHER_ORG = 20L;
    static final long OWN_LEDGER = 100L;
    static final long OTHER_LEDGER = 200L;

    final UserQueryService userQueryService = mock(UserQueryService.class);
    final OrganizationMemberRepository memberRepository = mock(OrganizationMemberRepository.class);
    final LedgerRepository ledgerRepository = mock(LedgerRepository.class);
    final DocumentVersionRepository versionRepository = mock(DocumentVersionRepository.class);
    final VersionAccessService access =
            new VersionAccessService(userQueryService, memberRepository, ledgerRepository, versionRepository);

    VersionAccessServiceTest() {
        givenUser(PLANNER_ID, true);
        givenUser(MEMBER_ID, false);
        given(memberRepository.findByAppUserIdAndActiveTrue(MEMBER_ID)).willReturn(List.of(
                OrganizationMember.create(OWN_ORG, MEMBER_ID, MemberResponsibility.PRIMARY, true, TestEntities.AT)));
        given(ledgerRepository.findById(OWN_LEDGER)).willReturn(Optional.of(ledgerOf(OWN_LEDGER, OWN_ORG)));
        given(ledgerRepository.findById(OTHER_LEDGER)).willReturn(Optional.of(ledgerOf(OTHER_LEDGER, OTHER_ORG)));
        given(versionRepository.findLedgerIdById(21L)).willReturn(Optional.of(OWN_LEDGER));
        given(versionRepository.findLedgerIdById(22L)).willReturn(Optional.of(OTHER_LEDGER));
    }

    @Test
    void 경영기획은_조직_제한이_없고_모든_원장을_볼_수_있다() {
        assertThat(access.visibleOrganizationIds(PLANNER_ID)).isEmpty();
        access.requireLedger(PLANNER_ID, OTHER_LEDGER);
        access.requireVersion(PLANNER_ID, 22L);
    }

    @Test
    void 조직_담당자는_활성_담당_조직만_볼_수_있다() {
        assertThat(access.visibleOrganizationIds(MEMBER_ID)).contains(Set.of(OWN_ORG));
        access.requireLedger(MEMBER_ID, OWN_LEDGER);
        access.requireVersion(MEMBER_ID, 21L);
    }

    @Test
    void 조직_담당자가_다른_조직_원장이나_버전을_보면_FORBIDDEN() {
        assertErrorCode(() -> access.requireLedger(MEMBER_ID, OTHER_LEDGER), ErrorCode.FORBIDDEN);
        assertErrorCode(() -> access.requireVersion(MEMBER_ID, 22L), ErrorCode.FORBIDDEN);
    }

    @Test
    void 담당_조직이_없는_계정은_어떤_원장도_볼_수_없다() {
        givenUser(3L, false);
        given(memberRepository.findByAppUserIdAndActiveTrue(3L)).willReturn(List.of());

        assertThat(access.visibleOrganizationIds(3L)).contains(Set.of());
        assertErrorCode(() -> access.requireLedger(3L, OWN_LEDGER), ErrorCode.FORBIDDEN);
    }

    @Test
    void 역할_미지정_계정은_조직_배정이_남아_있어도_어떤_원장도_볼_수_없다() {
        AppUser unassigned = mock(AppUser.class);
        given(unassigned.getRole()).willReturn(UserRole.UNASSIGNED);
        given(userQueryService.requireActiveUser(4L)).willReturn(unassigned);
        given(memberRepository.findByAppUserIdAndActiveTrue(4L)).willReturn(List.of(
                OrganizationMember.create(OWN_ORG, 4L, MemberResponsibility.PRIMARY, true, TestEntities.AT)));

        assertThat(access.visibleOrganizationIds(4L)).contains(Set.of());
        assertErrorCode(() -> access.requireLedger(4L, OWN_LEDGER), ErrorCode.FORBIDDEN);
    }

    @Test
    void 없는_원장이나_버전은_NOT_FOUND() {
        assertErrorCode(() -> access.requireLedger(PLANNER_ID, 999L), ErrorCode.NOT_FOUND);
        assertErrorCode(() -> access.requireVersion(PLANNER_ID, 999L), ErrorCode.NOT_FOUND);
    }

    @Test
    void 사용자_확인이_대상_조회보다_먼저다() {
        given(userQueryService.requireActiveUser(9L)).willThrow(new BusinessException(ErrorCode.UNAUTHENTICATED));

        assertErrorCode(() -> access.requireVersion(9L, 999L), ErrorCode.UNAUTHENTICATED);
    }

    private void givenUser(long id, boolean planner) {
        AppUser user = mock(AppUser.class);
        given(user.isPlanner()).willReturn(planner);
        given(userQueryService.requireActiveUser(id)).willReturn(user);
    }

    private static Ledger ledgerOf(long id, long organizationId) {
        Ledger ledger = TestEntities.ledger(id, 1L, null);
        ReflectionTestUtils.setField(ledger, "organizationId", organizationId);
        return ledger;
    }

    private static void assertErrorCode(Runnable call, ErrorCode expected) {
        assertThatThrownBy(call::run).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
