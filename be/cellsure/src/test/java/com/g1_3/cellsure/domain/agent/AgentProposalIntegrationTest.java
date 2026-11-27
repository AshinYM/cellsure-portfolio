package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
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
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * CELL-200(시제품): Agent 제안. 실제 보안 설정에 시험용 서비스 키 하나를 등록한다(CELL-198 시험과 같은 값).
 * 만들기는 서비스만, 확정·버리기는 사람 로그인만, 조회·확정은 확정 권한이 있는 사람만(PingPong 계약 A). 실제 DB, 시험마다 롤백.
 * 확정 실행 중 소명·승인·반려 경로와 실패 기록은 AgentProposalServiceTest(가짜 서비스)에서 본다.
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class AgentProposalIntegrationTest {

    static final String KEY = "test-service-key";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    JsonMapper jsonMapper;

    long planner;
    long otherPlanner;
    long member;
    long cycle;

    @BeforeEach
    void setUp() {
        planner = insertUser("sub-ap-planner", "PLANNER");
        otherPlanner = insertUser("sub-ap-planner2", "PLANNER");
        member = insertUser("sub-ap-member", "ORG_MEMBER");
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990200, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 2, 1), policy);
    }

    // ---- 만들기 -------------------------------------------------------------------

    @Test
    void 서비스가_만든_제안의_주인은_대신한_사용자이고_만든_쪽은_서비스_이름이_붙는다() throws Exception {
        JsonNode created = create(planner, holdProposal());

        assertThat(created.at("/agent_proposal_status").asString()).isEqualTo("PENDING");
        assertThat(created.at("/owner_app_user_id").asLong()).isEqualTo(planner);
        assertThat(created.at("/agent_proposal_proposed_by").asString()).isEqualTo("ax-mcp/planner-agent/aggregate");
        assertThat(created.at("/collection_cycle_id").asLong()).isEqualTo(cycle);
        assertThat(created.at("/agent_proposal_payload/decision").asString()).isEqualTo("HOLD");
    }

    @Test
    void 사람은_제안을_만들_수_없다() throws Exception {
        mockMvc.perform(post("/api/v1/agent-proposals").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(json(holdProposal())))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("Agent 제안은 서비스(AX)만 만들 수 있습니다."));
    }

    @Test
    void 대신하는_사용자의_권한을_넘는_제안은_만들_수_없다() throws Exception {
        // 집계 결정·승인 반려는 경영기획만. 부서 담당자를 대신해서는 만들 수 없다.
        asService(post("/api/v1/agent-proposals"), member).andExpectCreatedNot(holdProposal(), 403);
        Map<String, Object> review = Map.of("agent_proposal_kind", "REVIEW_DECISION", "agent_proposal_summary", "반려 제안",
                "agent_proposal_payload", Map.of("document_version_id", 1, "decision", "REJECT", "content", "보완 필요"));
        asService(post("/api/v1/agent-proposals"), member).andExpectCreatedNot(review, 403);
    }

    @Test
    void 종류와_필수_값이_맞지_않으면_만들지_않는다() throws Exception {
        asService(post("/api/v1/agent-proposals"), planner).andExpectCreatedNot(
                Map.of("agent_proposal_kind", "DELETE_ALL", "agent_proposal_summary", "x", "agent_proposal_payload", Map.of()), 400);
        asService(post("/api/v1/agent-proposals"), planner).andExpectCreatedNot(Map.of("agent_proposal_kind",
                "AGGREGATE_DECISION", "agent_proposal_summary", "x",
                "agent_proposal_payload", Map.of("collection_cycle_id", cycle, "decision", "DELETE", "content", "x")), 400);
        asService(post("/api/v1/agent-proposals"), planner).andExpectCreatedNot(Map.of("agent_proposal_kind",
                "AGGREGATE_DECISION", "agent_proposal_summary", "x",
                "agent_proposal_payload", Map.of("collection_cycle_id", 999999999, "decision", "HOLD", "content", "x")), 404);
    }

    // ---- 조회 ---------------------------------------------------------------------

    @Test
    void 목록_기본값은_내가_받은_제안이고_확정_권한이_없으면_있다는_것도_모른다() throws Exception {
        long id = create(planner, holdProposal()).at("/agent_proposal_id").asLong();

        mockMvc.perform(get("/api/v1/agent-proposals?status=PENDING").with(loggedIn(planner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].agent_proposal_id").value(String.valueOf(id)));
        mockMvc.perform(get("/api/v1/agent-proposals").with(loggedIn(otherPlanner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data").isEmpty());   // 기본 scope=mine
        // 기획 제안은 다른 경영기획도 본다(PingPong 계약 A, 정·부 2인). 부서 사용자는 404.
        mockMvc.perform(get("/api/v1/agent-proposals/" + id).with(loggedIn(otherPlanner)))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/v1/agent-proposals/" + id).with(loggedIn(member)))
                .andExpect(status().isNotFound());
        // 서비스도 대신하는 사용자의 것만 본다(AX가 목록을 읽을 때)
        mockMvc.perform(get("/api/v1/agent-proposals/" + id).header("X-Service-Key", KEY)
                        .header("X-On-Behalf-Of", String.valueOf(planner)))
                .andExpect(status().isOk());
    }

    // ---- 확정·버리기 ----------------------------------------------------------------

    @Test
    void 서비스는_확정하거나_버릴_수_없다() throws Exception {
        long id = create(planner, holdProposal()).at("/agent_proposal_id").asLong();
        for (String action : List.of("confirm", "discard")) {
            mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/" + action).header("X-Service-Key", KEY)
                            .header("X-On-Behalf-Of", String.valueOf(planner)).contentType("application/json").content("{}"))
                    .andExpect(status().isForbidden());
        }
        assertThat(statusOf(id)).isEqualTo("PENDING");
    }

    @Test
    void 사람이_고쳐서_확정하면_원안과_최종본과_확정자가_한_행에_남는다() throws Exception {
        long id = create(planner, holdProposal()).at("/agent_proposal_id").asLong();

        mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/confirm").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json")
                        .content(json(Map.of("final_content", "조직Y 첨부1 2026: 파일을 올려 주세요(고침)",
                                "agent_proposal_row_version", 1))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("CONFIRMED"))
                .andExpect(jsonPath("$.data.agent_proposal_payload.content").value("조직Y 첨부1 2026: 이 회차 파일을 올려 주세요."))
                .andExpect(jsonPath("$.data.agent_proposal_final_payload.content").value("조직Y 첨부1 2026: 파일을 올려 주세요(고침)"))
                .andExpect(jsonPath("$.data.agent_proposal_result.recorded_only").value(true))
                .andExpect(jsonPath("$.data.decided_by_app_user_id").value(String.valueOf(planner)))
                .andExpect(jsonPath("$.data.agent_proposal_row_version").value(2));

        Integer audits = jdbc.queryForObject("""
                select count(*) from audit_events where audit_event_target_type = 'AGENT_PROPOSAL'
                  and audit_event_target_key = ? and audit_event_action = 'AGENT_PROPOSAL_CONFIRMED'
                """, Integer.class, String.valueOf(id));
        assertThat(audits).isEqualTo(1);
    }

    @Test
    void 이미_처리했거나_화면이_옛_버전이면_확정하지_않는다() throws Exception {
        long id = create(planner, holdProposal()).at("/agent_proposal_id").asLong();

        mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/confirm").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(json(Map.of("agent_proposal_row_version", 9))))
                .andExpect(status().isConflict());
        mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/discard").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content("{}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("DISCARDED"));
        mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/confirm").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content("{}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value("이미 처리된 제안입니다(DISCARDED)."));
    }

    @Test
    void 확정_권한이_없는_사람은_확정할_수_없다() throws Exception {
        long id = create(planner, holdProposal()).at("/agent_proposal_id").asLong();
        mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/confirm").with(loggedIn(member)).with(csrf())
                        .contentType("application/json").content("{}"))
                .andExpect(status().isNotFound());
        assertThat(statusOf(id)).isEqualTo("PENDING");
    }

    // ---- 도우미 ------------------------------------------------------------------

    private Map<String, Object> holdProposal() {
        return Map.of("agent_proposal_kind", "AGGREGATE_DECISION", "agent_proposal_summary", "회차 집계 보류 제안",
                "agent_proposal_proposed_by", "planner-agent/aggregate",
                "agent_proposal_payload", Map.of("collection_cycle_id", cycle, "decision", "HOLD",
                        "content", "조직Y 첨부1 2026: 이 회차 파일을 올려 주세요."));
    }

    private JsonNode create(long onBehalfOf, Map<String, Object> body) throws Exception {
        String response = mockMvc.perform(post("/api/v1/agent-proposals").header("X-Service-Key", KEY)
                        .header("X-On-Behalf-Of", String.valueOf(onBehalfOf))
                        .contentType("application/json").content(json(body)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(response).get("data");
    }

    private ServiceCall asService(MockHttpServletRequestBuilder request, long onBehalfOf) {
        return new ServiceCall(request.header("X-Service-Key", KEY).header("X-On-Behalf-Of", String.valueOf(onBehalfOf)));
    }

    private final class ServiceCall {
        private final MockHttpServletRequestBuilder request;

        ServiceCall(MockHttpServletRequestBuilder request) {
            this.request = request;
        }

        void andExpectCreatedNot(Map<String, Object> body, int expected) throws Exception {
            mockMvc.perform(request.contentType("application/json").content(json(body)))
                    .andExpect(status().is(expected));
        }
    }

    private String statusOf(long id) {
        return jdbc.queryForObject("select agent_proposal_status from agent_proposals where agent_proposal_id = ?",
                String.class, id);
    }

    private String json(Object body) {
        return jsonMapper.writeValueAsString(body);
    }

    private long insertUser(String subject, String role) {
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
