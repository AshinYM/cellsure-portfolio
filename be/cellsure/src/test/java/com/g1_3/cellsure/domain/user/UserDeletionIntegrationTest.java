package com.g1_3.cellsure.domain.user;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

/**
 * 역할 미지정 사용자 삭제(API-AUTH-07, FR-M8-08, CELL-199). 실제 보안 설정·DB로 확인하고 롤백한다.
 * FK 위반 뒤에는 Postgres 트랜잭션이 중단되므로, 409 시험은 응답만 확인한다(롤백되어 아무것도 바뀌지 않는다).
 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class UserDeletionIntegrationTest {

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void 경영기획이_역할_미지정_사용자를_삭제하고_감사_기록을_남긴다() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "UNASSIGNED");

        deleteUser(planner, target)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.app_user_id").value(String.valueOf(target)));

        assertThat(jdbc.queryForObject("select count(*) from app_users where app_user_id = ?", Long.class, target))
                .isZero();
        Map<String, Object> audit = jdbc.queryForMap("""
                select app_user_id, audit_event_action, audit_event_target_type, audit_event_target_key
                from audit_events where audit_event_target_key = ? and audit_event_action = 'USER_DELETED'
                """, String.valueOf(target));
        assertThat(audit).containsEntry("app_user_id", planner)
                .containsEntry("audit_event_target_type", "APP_USER")
                .containsEntry("audit_event_target_key", String.valueOf(target));
    }

    @Test
    void 감사_기록의_대상_칸에만_남은_사용자는_삭제할_수_있다() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "UNASSIGNED");
        jdbc.update("""
                insert into audit_events (app_user_id, audit_event_action, audit_event_target_type,
                    audit_event_target_key, audit_event_occurred_at)
                values (?, 'USER_ASSIGNMENT_UPDATED', 'APP_USER', ?, now())
                """, planner, String.valueOf(target));

        deleteUser(planner, target).andExpect(status().isOk());
    }

    @Test
    void 경영기획이_아니면_403() throws Exception {
        long member = user("del-m", "ORG_MEMBER");
        long target = user("del-t", "UNASSIGNED");

        deleteUser(member, target).andExpect(status().isForbidden());
    }

    @Test
    void 대상이_없으면_404() throws Exception {
        long planner = user("del-p", "PLANNER");

        deleteUser(planner, Long.MAX_VALUE).andExpect(status().isNotFound());
    }

    @Test
    void 역할이_지정된_사용자는_409() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "ORG_MEMBER");

        deleteUser(planner, target)
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value("역할이 지정된 사용자는 삭제할 수 없습니다."));
        assertThat(jdbc.queryForObject("select count(*) from app_users where app_user_id = ?", Long.class, target))
                .isOne();
    }

    @Test
    void 비활성_배정_행이_남아_있으면_409() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "UNASSIGNED");
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('DEL-ORG', 'TEAM', 'DEL-ORG') returning organization_id
                """, Long.class);
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, 'PRIMARY', false)
                """, organization, target);

        deleteUser(planner, target).andExpect(status().isConflict());
    }

    @Test
    void 올린_파일이_이_사용자를_참조하면_409() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "UNASSIGNED");
        jdbc.update("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/del.xlsx', 'del.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?)
                """, target);

        deleteUser(planner, target)
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
    }

    @Test
    void 삭제된_사용자의_기존_세션은_다음_요청부터_401() throws Exception {
        long planner = user("del-p", "PLANNER");
        long target = user("del-t", "UNASSIGNED");
        mockMvc.perform(get("/api/v1/me").with(loggedIn(target))).andExpect(status().isOk());

        deleteUser(planner, target).andExpect(status().isOk());

        MockHttpSession session = new MockHttpSession();
        mockMvc.perform(get("/api/v1/me").with(loggedIn(target)).session(session))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"))
                .andExpect(jsonPath("$.error.message").value("삭제된 계정입니다. 다시 로그인해 주세요."));
        assertThat(session.isInvalid()).isTrue();
    }

    private ResultActions deleteUser(long actor, long target) throws Exception {
        return mockMvc.perform(delete("/api/v1/users/" + target).with(loggedIn(actor)).with(csrf()));
    }

    private long user(String subject, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role);
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }
}
