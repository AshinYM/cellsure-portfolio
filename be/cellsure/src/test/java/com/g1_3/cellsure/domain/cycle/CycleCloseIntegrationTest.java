package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

import tools.jackson.databind.json.JsonMapper;

/**
 * API-SY-05·06 회차 마감·재개(PingPong 계약 B, 11/27 PM). 경영기획 사람 로그인만, 서비스 키는 403.
 * 마감하면 그 회차의 쓰기가 막히고(CycleLockIntegrationTest), 재개하면 다시 쓸 수 있다. 실제 DB, 시험마다 롤백.
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class CycleCloseIntegrationTest {

    static final String SERVICE_KEY = "test-service-key";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;

    long planner;
    long member;
    long cycle;

    @BeforeEach
    void setUp() {
        planner = user("sub-close-planner", "PLANNER");
        member = user("sub-close-member", "ORG_MEMBER");
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990500, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 12, 1), policy);
    }

    @Test
    void 경영기획이_열린_회차를_마감하면_마감_시각_마감자와_감사_기록이_남는다() throws Exception {
        close(planner, 1, "12월 집계 확정")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.collection_cycle_status").value("CLOSED"))
                .andExpect(jsonPath("$.data.collection_cycle_closed_at").isNotEmpty())
                .andExpect(jsonPath("$.data.closed_by_app_user_id").value(String.valueOf(planner)))
                .andExpect(jsonPath("$.data.collection_cycle_row_version").value(2));

        assertThat(jdbc.queryForMap("""
                select audit_event_target_type, audit_event_redacted_detail ->> 'reason' as reason from audit_events
                where audit_event_action = 'CYCLE_CLOSED' and audit_event_target_key = ?
                """, String.valueOf(cycle)))
                .containsEntry("audit_event_target_type", "COLLECTION_CYCLE").containsEntry("reason", "12월 집계 확정");
    }

    @Test
    void 부서_사용자와_서비스_키는_마감할_수_없다() throws Exception {
        close(member, 1, "마감").andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/cycles/" + cycle + "/close").header("X-Service-Key", SERVICE_KEY)
                        .header("X-On-Behalf-Of", String.valueOf(planner)).contentType("application/json")
                        .content(body(1, "마감")))
                .andExpect(status().isForbidden());
        assertThat(statusOf()).isEqualTo("OPEN");
    }

    @Test
    void 화면이_옛_버전이거나_이미_마감된_회차는_409다() throws Exception {
        close(planner, 9, "마감").andExpect(status().isConflict());
        close(planner, 1, "마감").andExpect(status().isOk());
        close(planner, 2, "다시 마감").andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value("이미 마감된 회차입니다."));
    }

    @Test
    void 사유가_없거나_500자를_넘으면_400이다() throws Exception {
        close(planner, 1, " ").andExpect(status().isBadRequest());
        close(planner, 1, "가".repeat(501)).andExpect(status().isBadRequest());
        assertThat(statusOf()).isEqualTo("OPEN");
    }

    @Test
    void 재개하면_다시_열리고_마감_기록은_비우며_감사_기록이_남는다() throws Exception {
        close(planner, 1, "마감").andExpect(status().isOk());

        mockMvc.perform(post("/api/v1/cycles/" + cycle + "/reopen").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(body(2, "보완 제출 받기")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.collection_cycle_status").value("OPEN"))
                .andExpect(jsonPath("$.data.collection_cycle_closed_at").doesNotExist())
                .andExpect(jsonPath("$.data.closed_by_app_user_id").doesNotExist());

        assertThat(jdbc.queryForObject("""
                select count(*) from audit_events where audit_event_action = 'CYCLE_REOPENED' and audit_event_target_key = ?
                """, Integer.class, String.valueOf(cycle))).isOne();
        // 다시 열린 회차에는 쓸 수 있다(조정 저장).
        mockMvc.perform(post("/api/v1/cycles/" + cycle + "/adjustments")
                        .with(loggedIn(planner)).with(csrf()).contentType("application/json").content("{\"items\":[]}"))
                .andExpect(status().is2xxSuccessful());
    }

    @Test
    void 부서_사용자는_마감된_회차를_재개할_수_없다() throws Exception {
        close(planner, 1, "마감").andExpect(status().isOk());

        mockMvc.perform(post("/api/v1/cycles/" + cycle + "/reopen").with(loggedIn(member)).with(csrf())
                        .contentType("application/json").content(body(2, "재개")))
                .andExpect(status().isForbidden());
        assertThat(statusOf()).isEqualTo("CLOSED");
    }

    @Test
    void 열린_회차는_재개할_수_없다() throws Exception {
        mockMvc.perform(post("/api/v1/cycles/" + cycle + "/reopen").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(body(1, "재개")))
                .andExpect(status().isConflict());
    }

    private ResultActions close(long actor, int rowVersion, String reason) throws Exception {
        return mockMvc.perform(post("/api/v1/cycles/" + cycle + "/close").with(loggedIn(actor)).with(csrf())
                .contentType("application/json").content(body(rowVersion, reason)));
    }

    private String body(int rowVersion, String reason) {
        return jsonMapper.writeValueAsString(Map.of("collection_cycle_row_version", rowVersion, "reason", reason));
    }

    private String statusOf() {
        return jdbc.queryForObject("select collection_cycle_status from collection_cycles where collection_cycle_id = ?",
                String.class, cycle);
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
