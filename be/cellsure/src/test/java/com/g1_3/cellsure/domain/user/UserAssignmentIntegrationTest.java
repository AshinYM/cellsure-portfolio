package com.g1_3.cellsure.domain.user;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;

/** 실제 DB에서 row_version 증가와 감사 기록을 확인한다. 테스트가 끝나면 롤백된다. */
@SpringBootTest
@Transactional
class UserAssignmentIntegrationTest {

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    UserAssignmentService userAssignmentService;

    @Test
    void 배정을_저장하면_row_version이_오르고_해제는_행을_남기며_감사_기록이_쌓인다() {
        long planner = insertUser("it-planner", UserRole.PLANNER);
        long member = insertUser("it-member", UserRole.ORG_MEMBER);
        long organization = insertOrganization("IT-ORG-1");

        IdentityResponse assigned = userAssignmentService.assign(planner, member, new UserAssignmentRequest(
                UserRole.PLANNER, 1,
                List.of(new MembershipAssignment(organization, MemberResponsibility.PRIMARY, true, null))));

        assertThat(assigned.user().appUserRole()).isEqualTo(UserRole.PLANNER);
        assertThat(assigned.user().appUserRowVersion()).isEqualTo(2);
        assertThat(assigned.memberships()).singleElement().satisfies(m -> {
            assertThat(m.organizationId()).isEqualTo(organization);
            assertThat(m.organizationMemberActive()).isTrue();
            assertThat(m.organizationMemberRowVersion()).isEqualTo(1);
        });

        IdentityResponse released = userAssignmentService.assign(planner, member, new UserAssignmentRequest(
                UserRole.PLANNER, 2,
                List.of(new MembershipAssignment(organization, MemberResponsibility.PRIMARY, false, 1))));

        assertThat(released.user().appUserRowVersion()).isEqualTo(2);
        assertThat(released.memberships()).singleElement().satisfies(m -> {
            assertThat(m.organizationMemberActive()).isFalse();
            assertThat(m.organizationMemberRowVersion()).isEqualTo(2);
        });
        assertThat(jdbc.queryForObject(
                "select count(*) from audit_events where audit_event_target_key = ? and app_user_id = ?",
                Integer.class, String.valueOf(member), planner)).isEqualTo(2);
    }

    private long insertUser(String subject, UserRole role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role.name());
    }

    private long insertOrganization(String key) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
    }
}
