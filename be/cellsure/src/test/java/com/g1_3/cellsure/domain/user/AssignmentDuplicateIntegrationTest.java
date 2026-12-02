package com.g1_3.cellsure.domain.user;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;

import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest.PreviousPrimaryAfter;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 사용자 권한 중복 지정 차단(UI-02, FR-M8-02, FN-SY-01, API-AUTH-05).
 * 충돌 때 배정과 감사 기록이 함께 롤백되는지, 동시 요청 중 하나만 성공하는지 보려고 테스트 트랜잭션 없이 실제로 커밋한다.
 * 이 클래스가 만든 행은 테스트마다 지운다.
 */
@SpringBootTest
class AssignmentDuplicateIntegrationTest {

    static final MemberResponsibility PRIMARY = MemberResponsibility.PRIMARY;
    static final MemberResponsibility BACKUP = MemberResponsibility.BACKUP;
    static final String PREFIX = "ad-";

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    UserAssignmentService service;

    long planner;

    @BeforeEach
    void setUp() {
        cleanUp();
        planner = user("p1", UserRole.PLANNER);
    }

    @AfterEach
    void cleanUp() {
        jdbc.update("""
                delete from audit_events where app_user_id in (select app_user_id from app_users
                    where app_user_oauth_subject like 'ad-%')
                """);
        jdbc.update("""
                delete from organization_members where app_user_id in (select app_user_id from app_users
                    where app_user_oauth_subject like 'ad-%')
                """);
        jdbc.update("delete from app_users where app_user_oauth_subject like 'ad-%'");
        jdbc.update("delete from organizations where organization_key like 'AD-%'");
    }

    @Test
    void 정이_있는_조직에_새_정을_지정하면_CONFLICT이고_배정과_감사_기록이_모두_롤백된다() {
        long organization = organization("AD-ORG-1");
        long primary = member("m1", organization, PRIMARY);
        long newcomer = user("m2", UserRole.UNASSIGNED);

        assertConflict(() -> service.assign(planner, newcomer, add(UserRole.ORG_MEMBER, organization, PRIMARY)),
                "조직 'AD-ORG-1'의 책임 정(PRIMARY)은 이미 ad-m1님이 맡고 있습니다.");

        assertThat(roleOf(newcomer)).isEqualTo("UNASSIGNED");
        assertThat(membershipCount(newcomer)).isZero();
        assertThat(auditCount(newcomer)).isZero();
        assertThat(activeHolders(organization, PRIMARY)).containsExactly(primary);
    }

    @Test
    void 부가_있는_조직에_새_부를_지정하면_CONFLICT() {
        long organization = organization("AD-ORG-1");
        member("m1", organization, PRIMARY);
        long backup = member("m2", organization, BACKUP);
        long newcomer = user("m3", UserRole.ORG_MEMBER);

        assertConflict(() -> service.assign(planner, newcomer, add(UserRole.ORG_MEMBER, organization, BACKUP)),
                "조직 'AD-ORG-1'의 책임 부(BACKUP)는 이미 ad-m2님이 맡고 있습니다.");

        assertThat(membershipCount(newcomer)).isZero();
        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
    }

    @Test
    void 빈_자리에는_정과_부를_한_명씩_지정할_수_있다() {
        long organization = organization("AD-ORG-1");
        long primary = user("m1", UserRole.UNASSIGNED);
        long backup = user("m2", UserRole.UNASSIGNED);

        service.assign(planner, primary, add(UserRole.ORG_MEMBER, organization, PRIMARY));
        service.assign(planner, backup, add(UserRole.ORG_MEMBER, organization, BACKUP));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(primary);
        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
        assertThat(auditCount(backup)).isEqualTo(1);
    }

    @Test
    void 한_사람에게_두번째_활성_조직을_더하면_CONFLICT() {
        long first = organization("AD-ORG-1");
        long second = organization("AD-ORG-2");
        long person = member("m1", first, BACKUP);

        assertConflict(() -> service.assign(planner, person, add(UserRole.ORG_MEMBER, second, BACKUP)),
                "조직 담당자는 활성 담당 조직을 한 곳만 맡을 수 있습니다.");

        assertThat(membershipCount(person)).isEqualTo(1);
        assertThat(auditCount(person)).isZero();
    }

    @Test
    void 기존_조직을_해제하면서_다른_조직의_빈_자리로_옮길_수_있다() {
        long first = organization("AD-ORG-1");
        long second = organization("AD-ORG-2");
        long person = member("m1", first, BACKUP);

        service.assign(planner, person, new UserAssignmentRequest(UserRole.ORG_MEMBER, 1, List.of(
                new MembershipAssignment(first, BACKUP, false, 1),
                new MembershipAssignment(second, BACKUP, true, null))));

        assertThat(activeHolders(first, BACKUP)).isEmpty();
        assertThat(activeHolders(second, BACKUP)).containsExactly(person);
    }

    @Test
    void 해제된_배정을_다시_켜서_차지된_자리에_들어가면_CONFLICT() {
        long organization = organization("AD-ORG-1");
        member("m1", organization, PRIMARY);
        long backup = member("m2", organization, BACKUP);
        long returning = user("m3", UserRole.ORG_MEMBER);
        insertMembership(organization, returning, BACKUP, false);

        assertConflict(() -> service.assign(planner, returning, keep(UserRole.ORG_MEMBER, organization, BACKUP, true)),
                "책임 부(BACKUP)는 이미 ad-m2님이");

        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
    }

    @Test
    void 경영기획을_조직_담당자로_바꿔_차지된_자리가_겹치면_CONFLICT() {
        long organization = organization("AD-ORG-1");
        long primary = member("m1", organization, PRIMARY);
        long former = user("p2", UserRole.PLANNER);
        user("p3", UserRole.PLANNER);
        insertMembership(organization, former, PRIMARY, true);

        assertConflict(() -> service.assign(planner, former, new UserAssignmentRequest(UserRole.ORG_MEMBER, 1,
                List.of())), "책임 정(PRIMARY)은 이미 ad-m1님이");

        assertThat(roleOf(former)).isEqualTo("PLANNER");
        assertThat(auditCount(former)).isZero();
        assertThat(activeHolders(organization, PRIMARY)).containsExactly(primary, former);
    }

    @Test
    void 경영기획의_배정은_정_부_자리로_세지_않는다() {
        long organization = organization("AD-ORG-1");
        long other = organization("AD-ORG-2");
        member("m1", organization, PRIMARY);
        long planningMember = user("p2", UserRole.UNASSIGNED);

        service.assign(planner, planningMember, new UserAssignmentRequest(UserRole.PLANNER, 1, List.of(
                new MembershipAssignment(organization, PRIMARY, true, null),
                new MembershipAssignment(other, PRIMARY, true, null))));
        long nextMember = user("m2", UserRole.UNASSIGNED);
        service.assign(planner, nextMember, add(UserRole.ORG_MEMBER, other, PRIMARY));

        assertThat(roleOf(planningMember)).isEqualTo("PLANNER");
        assertThat(activeHolders(other, PRIMARY)).containsExactly(planningMember, nextMember);
    }

    @Test
    void 다른_사람들_사이의_기존_중복은_무관한_저장을_막지_않는다() {
        long organization = organization("AD-ORG-1");
        member("m1", organization, PRIMARY);
        member("m2", organization, PRIMARY);
        long backup = user("m3", UserRole.UNASSIGNED);

        service.assign(planner, backup, add(UserRole.ORG_MEMBER, organization, BACKUP));

        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
    }

    @Test
    void 같은_자리에_두_요청이_동시에_들어오면_하나만_성공한다() throws Exception {
        long organization = organization("AD-ORG-1");
        long first = user("m1", UserRole.UNASSIGNED);
        long second = user("m2", UserRole.UNASSIGNED);

        List<Object> results = concurrently(
                () -> service.assign(planner, first, add(UserRole.ORG_MEMBER, organization, PRIMARY)),
                () -> service.assign(planner, second, add(UserRole.ORG_MEMBER, organization, PRIMARY)));

        assertThat(results).filteredOn(BusinessException.class::isInstance).singleElement()
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        assertThat(activeHolders(organization, PRIMARY)).hasSize(1);
        assertThat(auditCount(first) + auditCount(second)).isEqualTo(1);
    }

    @Test
    void 한_사람을_두_조직에_동시에_배정하면_하나만_성공한다() throws Exception {
        long first = organization("AD-ORG-1");
        long second = organization("AD-ORG-2");
        long person = user("m1", UserRole.ORG_MEMBER);

        List<Object> results = concurrently(
                () -> service.assign(planner, person, add(UserRole.ORG_MEMBER, first, PRIMARY)),
                () -> service.assign(planner, person, add(UserRole.ORG_MEMBER, second, PRIMARY)));

        assertThat(results).filteredOn(BusinessException.class::isInstance).singleElement()
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        assertThat(jdbc.queryForObject("""
                select count(*) from organization_members where app_user_id = ? and organization_member_active
                """, Integer.class, person)).isEqualTo(1);
    }

    @Test
    void 책임_정을_한_번에_교체하면_기존_정은_해제되고_새_정이_지정된다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long backup = member("m2", organization, BACKUP);
        long newPrimary = user("m3", UserRole.UNASSIGNED);

        PrimaryReplacementResponse response = service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(newPrimary);
        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
        assertThat(roleOf(newPrimary)).isEqualTo("ORG_MEMBER");
        assertThat(response.primary().user().appUserRowVersion()).isEqualTo(2);
        assertThat(response.previousPrimary().memberships()).singleElement()
                .satisfies(m -> assertThat(m.organizationMemberActive()).isFalse());
        assertThat(auditCount(oldPrimary)).isEqualTo(1);
        assertThat(auditCount(newPrimary)).isEqualTo(1);
        assertThat(membershipCount(oldPrimary)).as("해제는 배정 행을 지우지 않는다").isEqualTo(1);
    }

    @Test
    void 부를_정으로_올리고_기존_정을_부로_내릴_수_있다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long backup = member("m2", organization, BACKUP);

        service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(backup, 1, oldPrimary, 1, PreviousPrimaryAfter.BACKUP));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(backup);
        assertThat(activeHolders(organization, BACKUP)).containsExactly(oldPrimary);
    }

    @Test
    void 정이_없는_조직에는_기존_정_없이_지정한다() {
        long organization = organization("AD-ORG-1");
        long newPrimary = user("m1", UserRole.ORG_MEMBER);

        service.replacePrimary(planner, organization, new PrimaryReplacementRequest(newPrimary, 1, null, null, null));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(newPrimary);
    }

    @Test
    void 화면이_본_기존_정이_그사이_바뀌었으면_CONFLICT이고_기존_정이_유지된다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long stale = user("m2", UserRole.ORG_MEMBER);
        long newPrimary = user("m3", UserRole.ORG_MEMBER);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, stale, 1, PreviousPrimaryAfter.RELEASE)),
                "책임 정이 그사이 바뀌었습니다.");
        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, 9, PreviousPrimaryAfter.RELEASE)));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
    }

    @Test
    void 새_정이_다른_조직_담당이면_CONFLICT이고_교체_전체가_롤백된다() {
        long organization = organization("AD-ORG-1");
        long elsewhere = organization("AD-ORG-2");
        long oldPrimary = member("m1", organization, PRIMARY);
        long busy = member("m2", elsewhere, BACKUP);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(busy, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                "활성 담당 조직을 한 곳만");

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
        assertThat(membershipCount(busy)).isEqualTo(1);
        assertThat(auditCount(oldPrimary) + auditCount(busy)).isZero();
    }

    @Test
    void 기존_정을_부로_내릴_때_부_자리가_차_있으면_CONFLICT이고_롤백된다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long backup = member("m2", organization, BACKUP);
        long newPrimary = user("m3", UserRole.ORG_MEMBER);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, 1, PreviousPrimaryAfter.BACKUP)),
                "책임 부(BACKUP)는 이미 ad-m2님이");

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
        assertThat(activeHolders(organization, BACKUP)).containsExactly(backup);
        assertThat(membershipCount(newPrimary)).isZero();
        assertThat(auditCount(oldPrimary) + auditCount(newPrimary)).isZero();
    }

    @Test
    void 교체_뒤에도_마지막_정_단독_해제는_막힌다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long newPrimary = user("m2", UserRole.ORG_MEMBER);
        service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE));

        assertConflict(() -> service.assign(planner, newPrimary, keep(UserRole.ORG_MEMBER, organization, PRIMARY,
                false)), "활성 정(PRIMARY) 담당자가 0명이 됩니다.");
        assertThat(activeHolders(organization, PRIMARY)).containsExactly(newPrimary);
    }

    @Test
    void 해제된_전_담당자를_다시_정으로_세우면_기존_배정_행을_되살리고_이력을_남긴다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long returning = user("m2", UserRole.ORG_MEMBER);
        insertMembership(organization, returning, BACKUP, false);

        PrimaryReplacementResponse response = service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(returning, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(returning);
        assertThat(membershipCount(returning)).isEqualTo(1);
        assertThat(membershipCount(oldPrimary)).isEqualTo(1);
        assertThat(response.primary().memberships()).singleElement()
                .satisfies(m -> assertThat(m.organizationMemberRowVersion()).isEqualTo(2));
        assertThat(response.previousPrimary().memberships()).singleElement()
                .satisfies(m -> assertThat(m.organizationMemberRowVersion()).isEqualTo(2));
    }

    @Test
    void 기존_정이_있는데_기존_정_필드를_모두_빼면_덮어쓰지_못하고_CONFLICT() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long newPrimary = user("m2", UserRole.ORG_MEMBER);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, null, null, null)), "책임 정이 그사이 바뀌었습니다.");

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
        assertThat(membershipCount(newPrimary)).isZero();
    }

    @Test
    void 필수값_누락_기존_정_필드_일부_누락_같은_사람은_INVALID_REQUEST() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long newPrimary = user("m2", UserRole.ORG_MEMBER);

        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(null, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                ErrorCode.INVALID_REQUEST);
        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, null, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                ErrorCode.INVALID_REQUEST);
        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, 1, null)), ErrorCode.INVALID_REQUEST);
        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, oldPrimary, null, PreviousPrimaryAfter.RELEASE)),
                ErrorCode.INVALID_REQUEST);
        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(oldPrimary, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                ErrorCode.INVALID_REQUEST);

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
    }

    @Test
    void 없는_조직이나_사용자는_NOT_FOUND() {
        long organization = organization("AD-ORG-1");
        long newPrimary = user("m1", UserRole.ORG_MEMBER);

        assertError(() -> service.replacePrimary(planner, -1L,
                new PrimaryReplacementRequest(newPrimary, 1, null, null, null)), ErrorCode.NOT_FOUND);
        assertError(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(-1L, 1, null, null, null)), ErrorCode.NOT_FOUND);
    }

    @Test
    void 새_정_사용자의_버전이_다르면_CONFLICT이고_배정과_감사_기록이_남지_않는다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long newPrimary = user("m2", UserRole.ORG_MEMBER);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 5, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)));

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
        assertThat(membershipCount(newPrimary)).isZero();
        assertThat(auditCount(oldPrimary) + auditCount(newPrimary)).isZero();
    }

    @Test
    void 기존_정이_여러_명인_조직은_교체하지_않고_CONFLICT() {
        long organization = organization("AD-ORG-1");
        long first = member("m1", organization, PRIMARY);
        long second = member("m2", organization, PRIMARY);
        long newPrimary = user("m3", UserRole.ORG_MEMBER);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(newPrimary, 1, first, 1, PreviousPrimaryAfter.RELEASE)),
                "활성 정(PRIMARY)이 여러 명");

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(first, second);
        assertThat(membershipCount(newPrimary)).isZero();
    }

    @Test
    void 비활성_사용자는_새_정이_될_수_없다() {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long inactive = user("m2", UserRole.ORG_MEMBER);
        jdbc.update("update app_users set app_user_active = false where app_user_id = ?", inactive);

        assertConflict(() -> service.replacePrimary(planner, organization,
                new PrimaryReplacementRequest(inactive, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                "비활성 사용자");

        assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);
    }

    @Test
    void 경영기획을_새_정으로_세우면_조직_담당자가_되고_최소_인원은_지킨다() {
        List<Long> others = jdbc.queryForList("""
                select app_user_id from app_users where app_user_role = 'PLANNER' and app_user_active
                    and app_user_oauth_subject not like 'ad-%'
                """, Long.class);
        others.forEach(id -> jdbc.update("update app_users set app_user_active = false where app_user_id = ?", id));
        try {
            long organization = organization("AD-ORG-1");
            long oldPrimary = member("m1", organization, PRIMARY);
            long second = user("p2", UserRole.PLANNER);

            assertConflict(() -> service.replacePrimary(planner, organization,
                    new PrimaryReplacementRequest(second, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE)),
                    "경영기획");
            assertThat(roleOf(second)).isEqualTo("PLANNER");
            assertThat(activeHolders(organization, PRIMARY)).containsExactly(oldPrimary);

            user("p3", UserRole.PLANNER);
            service.replacePrimary(planner, organization,
                    new PrimaryReplacementRequest(second, 1, oldPrimary, 1, PreviousPrimaryAfter.RELEASE));

            assertThat(roleOf(second)).isEqualTo("ORG_MEMBER");
            assertThat(activeHolders(organization, PRIMARY)).containsExactly(second);
        } finally {
            others.forEach(id -> jdbc.update("update app_users set app_user_active = true where app_user_id = ?", id));
        }
    }

    @Test
    void 같은_조직의_정_교체가_동시에_들어오면_하나만_성공한다() throws Exception {
        long organization = organization("AD-ORG-1");
        long oldPrimary = member("m1", organization, PRIMARY);
        long first = user("m2", UserRole.ORG_MEMBER);
        long second = user("m3", UserRole.ORG_MEMBER);

        List<Object> results = concurrently(
                () -> service.replacePrimary(planner, organization,
                        new PrimaryReplacementRequest(first, 1, oldPrimary, 1, PreviousPrimaryAfter.BACKUP)),
                () -> service.replacePrimary(planner, organization,
                        new PrimaryReplacementRequest(second, 1, oldPrimary, 1, PreviousPrimaryAfter.BACKUP)));

        assertThat(results).filteredOn(BusinessException.class::isInstance).singleElement()
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        assertThat(activeHolders(organization, PRIMARY)).hasSize(1);
        assertThat(activeHolders(organization, BACKUP)).containsExactly(oldPrimary);
        assertThat(auditCount(first) + auditCount(second)).isEqualTo(1);
    }

    @Test
    void 교체와_일반_배정이_같은_정_자리에_동시에_들어와도_정은_한_명이다() throws Exception {
        long organization = organization("AD-ORG-1");
        long newPrimary = user("m1", UserRole.ORG_MEMBER);
        long other = user("m2", UserRole.UNASSIGNED);

        List<Object> results = concurrently(
                () -> service.replacePrimary(planner, organization,
                        new PrimaryReplacementRequest(newPrimary, 1, null, null, null)),
                () -> service.assign(planner, other, add(UserRole.ORG_MEMBER, organization, PRIMARY)));

        assertThat(results).filteredOn(BusinessException.class::isInstance).singleElement()
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        assertThat(activeHolders(organization, PRIMARY)).hasSize(1);
    }

    private static void assertError(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode code) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(code));
    }

    /** 두 작업을 동시에 시작해 결과(성공이면 응답, 실패면 예외)를 모은다. */
    private static List<Object> concurrently(Callable<?>... calls) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(calls.length);
        CountDownLatch start = new CountDownLatch(1);
        try {
            List<Future<Object>> futures = new ArrayList<>();
            for (Callable<?> call : calls) {
                futures.add(pool.submit(() -> {
                    start.await();
                    try {
                        return call.call();
                    } catch (BusinessException e) {
                        return e;
                    }
                }));
            }
            start.countDown();
            List<Object> results = new ArrayList<>();
            for (Future<Object> future : futures) {
                results.add(future.get(30, TimeUnit.SECONDS));
            }
            return results;
        } finally {
            pool.shutdownNow();
        }
    }

    private static UserAssignmentRequest add(UserRole role, long organization, MemberResponsibility responsibility) {
        return new UserAssignmentRequest(role, 1,
                List.of(new MembershipAssignment(organization, responsibility, true, null)));
    }

    private static UserAssignmentRequest keep(UserRole role, long organization, MemberResponsibility responsibility,
            boolean active) {
        return new UserAssignmentRequest(role, 1,
                List.of(new MembershipAssignment(organization, responsibility, active, 1)));
    }

    private static void assertConflict(org.assertj.core.api.ThrowableAssert.ThrowingCallable call,
            String... messageParts) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
            if (messageParts.length > 0) {
                assertThat(e.getMessage()).contains(messageParts);
            }
        });
    }

    private long user(String name, UserRole role) {
        String subject = PREFIX + name;
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role.name());
    }

    private long organization(String key) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
    }

    private long member(String name, long organization, MemberResponsibility responsibility) {
        long user = user(name, UserRole.ORG_MEMBER);
        insertMembership(organization, user, responsibility, true);
        return user;
    }

    private void insertMembership(long organization, long user, MemberResponsibility responsibility, boolean active) {
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, ?, ?)
                """, organization, user, responsibility.name(), active);
    }

    private List<Long> activeHolders(long organization, MemberResponsibility responsibility) {
        return jdbc.queryForList("""
                select app_user_id from organization_members
                where organization_id = ? and organization_member_responsibility = ? and organization_member_active
                order by app_user_id
                """, Long.class, organization, responsibility.name());
    }

    private String roleOf(long user) {
        return jdbc.queryForObject("select app_user_role from app_users where app_user_id = ?", String.class, user);
    }

    private int membershipCount(long user) {
        return jdbc.queryForObject("select count(*) from organization_members where app_user_id = ?", Integer.class,
                user);
    }

    private int auditCount(long target) {
        return jdbc.queryForObject("select count(*) from audit_events where audit_event_target_key = ?",
                Integer.class, String.valueOf(target));
    }
}
