package com.g1_3.cellsure.domain.user;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 역할·조직 배정의 최소 인원 검사(API-AUTH-05, 기획서 3장, 11/25 PM 결정 D-20, 12/1 PM 결정: 부 0명 허용·정 필수).
 * 실제 DB에서 확인하고 롤백한다.
 * 다른 시험 자료의 경영기획이 세어지지 않도록 시작할 때 기존 경영기획을 모두 비활성으로 둔다.
 */
@SpringBootTest
@Transactional
class AssignmentMinimumIntegrationTest {

    static final MemberResponsibility PRIMARY = MemberResponsibility.PRIMARY;
    static final MemberResponsibility BACKUP = MemberResponsibility.BACKUP;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    UserAssignmentService service;

    @BeforeEach
    void onlyTestPlanners() {
        jdbc.update("update app_users set app_user_active = false where app_user_role = 'PLANNER'");
    }

    @Test
    void 경영기획이_2명_이상_남으면_자기_역할도_바꿀_수_있다() {
        long me = user("am-p1", UserRole.PLANNER);
        user("am-p2", UserRole.PLANNER);
        user("am-p3", UserRole.PLANNER);

        service.assign(me, me, new UserAssignmentRequest(UserRole.ORG_MEMBER, 1, List.of()));

        assertThat(roleOf(me)).isEqualTo("ORG_MEMBER");
    }

    @Test
    void 경영기획_2명_중_1명을_다른_역할로_바꾸면_CONFLICT이고_아무것도_바꾸지_않는다() {
        long me = user("am-p1", UserRole.PLANNER);
        long other = user("am-p2", UserRole.PLANNER);

        assertConflict(() -> service.assign(me, other, new UserAssignmentRequest(UserRole.ORG_MEMBER, 1, List.of())),
                "경영기획");
        assertConflict(() -> service.assign(me, me, new UserAssignmentRequest(UserRole.ORG_MEMBER, 1, List.of())),
                "경영기획");
        assertThat(roleOf(other)).isEqualTo("PLANNER");
        assertThat(roleOf(me)).isEqualTo("PLANNER");
    }

    @Test
    void 조직의_마지막_정을_부로_바꾸면_CONFLICT() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);
        member("am-m2", organization, BACKUP);

        assertConflict(() -> service.assign(planner, primary, keep(UserRole.ORG_MEMBER, organization, BACKUP, true)),
                "변경하면 조직 'AM-ORG-1'의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 정 담당자를 먼저 지정해 주세요.");
        assertThat(responsibilityOf(primary, organization)).isEqualTo("PRIMARY");
    }

    @Test
    void 조직의_마지막_정을_담당_해제하면_CONFLICT() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);

        assertConflict(() -> service.assign(planner, primary, keep(UserRole.ORG_MEMBER, organization, PRIMARY, false)),
                "변경하면 조직 'AM-ORG-1'의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 정 담당자를 먼저 지정해 주세요.");
        assertThat(activeOf(primary, organization)).isTrue();
    }

    @Test
    void 조직의_마지막_부를_담당_해제해도_저장된다() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);
        long backup = member("am-m2", organization, BACKUP);

        service.assign(planner, backup, keep(UserRole.ORG_MEMBER, organization, BACKUP, false));

        assertThat(activeOf(backup, organization)).isFalse();
        assertThat(activeOf(primary, organization)).isTrue();
    }

    @Test
    void 조직의_유일한_부를_다른_역할로_바꿔_부가_0명이_되어도_저장된다() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);
        long backup = member("am-m2", organization, BACKUP);

        service.assign(planner, backup, new UserAssignmentRequest(UserRole.PLANNER, 1, List.of()));

        assertThat(roleOf(backup)).isEqualTo("PLANNER");
        assertThat(activeOf(primary, organization)).isTrue();
    }

    @Test
    void 조직의_유일한_정을_다른_역할로_바꾸면_CONFLICT() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);
        member("am-m2", organization, BACKUP);

        assertConflict(() -> service.assign(planner, primary, new UserAssignmentRequest(UserRole.PLANNER, 1, List.of())),
                "변경하면 조직 'AM-ORG-1'의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 정 담당자를 먼저 지정해 주세요.");
        assertThat(roleOf(primary)).isEqualTo("ORG_MEMBER");
    }

    @Test
    void 정_부가_없는_조직에_첫_담당자를_배정할_수_있다() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long first = user("am-m1", UserRole.UNASSIGNED);

        service.assign(planner, first, add(UserRole.ORG_MEMBER, organization, PRIMARY));

        assertThat(responsibilityOf(first, organization)).isEqualTo("PRIMARY");
    }

    @Test
    void 경영기획이_1명뿐인_초기_상태에서도_다른_사용자를_배정할_수_있다() {
        long planner = user("am-p1", UserRole.PLANNER);
        long organization = organization("AM-ORG-1");
        long first = user("am-m1", UserRole.UNASSIGNED);
        long second = user("am-p2", UserRole.UNASSIGNED);

        service.assign(planner, first, add(UserRole.ORG_MEMBER, organization, PRIMARY));
        service.assign(planner, second, new UserAssignmentRequest(UserRole.PLANNER, 1, List.of()));

        assertThat(roleOf(first)).isEqualTo("ORG_MEMBER");
        assertThat(roleOf(second)).isEqualTo("PLANNER");
    }

    @Test
    void 새_정을_먼저_지정하면_기존_정을_해제할_수_있다() {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long oldPrimary = member("am-m1", organization, PRIMARY);
        member("am-m2", organization, BACKUP);
        long newPrimary = user("am-m3", UserRole.ORG_MEMBER);

        service.assign(planner, newPrimary, add(UserRole.ORG_MEMBER, organization, PRIMARY));
        service.assign(planner, oldPrimary, keep(UserRole.ORG_MEMBER, organization, PRIMARY, false));

        assertThat(activeOf(oldPrimary, organization)).isFalse();
    }

    /** 정 자리로 세지 않는 배정이 같은 조직에 있어도, 활성 정 담당자가 한 명뿐이면 그 정은 해제할 수 없다. */
    @ParameterizedTest
    @ValueSource(strings = {"INACTIVE_MEMBERSHIP", "PLANNER_ROLE", "INACTIVE_ACCOUNT"})
    void 정_자리로_세지_않는_배정이_있어도_마지막_활성_정은_해제할_수_없다(String ghost) {
        long planner = twoPlanners();
        long organization = organization("AM-ORG-1");
        long primary = member("am-m1", organization, PRIMARY);
        member("am-m2", organization, BACKUP);
        ghostPrimary(ghost, organization);

        assertConflict(() -> service.assign(planner, primary, keep(UserRole.ORG_MEMBER, organization, PRIMARY, false)),
                "변경하면 조직 'AM-ORG-1'의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 정 담당자를 먼저 지정해 주세요.");
        assertThat(activeOf(primary, organization)).isTrue();
    }

    private void ghostPrimary(String kind, long organization) {
        UserRole role = "PLANNER_ROLE".equals(kind) ? UserRole.PLANNER : UserRole.ORG_MEMBER;
        long user = user("am-ghost-" + kind, role);
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, 'PRIMARY', ?)
                """, organization, user, !"INACTIVE_MEMBERSHIP".equals(kind));
        if ("INACTIVE_ACCOUNT".equals(kind)) {
            jdbc.update("update app_users set app_user_active = false where app_user_id = ?", user);
        }
    }

    private long twoPlanners() {
        long planner = user("am-p1", UserRole.PLANNER);
        user("am-p2", UserRole.PLANNER);
        return planner;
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
            assertThat(e.getMessage()).contains(messageParts);
        });
    }

    private long user(String subject, UserRole role) {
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

    private long member(String subject, long organization, MemberResponsibility responsibility) {
        long user = user(subject, UserRole.ORG_MEMBER);
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, ?)
                """, organization, user, responsibility.name());
        return user;
    }

    private String roleOf(long user) {
        return jdbc.queryForObject("select app_user_role from app_users where app_user_id = ?", String.class, user);
    }

    private String responsibilityOf(long user, long organization) {
        return jdbc.queryForObject("""
                select organization_member_responsibility from organization_members
                where app_user_id = ? and organization_id = ?
                """, String.class, user, organization);
    }

    private boolean activeOf(long user, long organization) {
        return jdbc.queryForObject("""
                select organization_member_active from organization_members
                where app_user_id = ? and organization_id = ?
                """, Boolean.class, user, organization);
    }
}
