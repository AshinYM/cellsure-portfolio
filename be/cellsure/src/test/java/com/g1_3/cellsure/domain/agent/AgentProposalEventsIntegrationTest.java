package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.ArrayList;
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
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * CELL-200 Q4: 확정 이벤트 조회(GET /agent-proposals/events). AX가 사람이 FE에서 확정한 제안을 알아 A2A 후속을 보낸다.
 * ax-mcp는 대리 조회 키(CELL-198), notify-relay는 알림 전용 키(CELL-205)다. 실제 DB, 시험마다 롤백.
 * 개발 DB의 다른 결정과 섞이지 않게 시험 제안은 2099년에 결정된 것으로 두고 그 뒤만 묻는다.
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "notify-relay:fad8d25ead4b7045be174f6ca3eacafe9b80a0b4adda71e9b4b0db2dbb42d5c5",
        "cellsure.auth.notification-services=notify-relay"})
@AutoConfigureMockMvc
@Transactional
class AgentProposalEventsIntegrationTest {

    static final String KEY = "test-service-key";
    static final String RELAY_KEY = "test-relay-key";
    static final String PATH = "/api/v1/agent-proposals/events";
    static final String SINCE = "2099-01-01T00:00:00Z";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    JsonMapper jsonMapper;

    long owner;
    long decider;

    @BeforeEach
    void setUp() {
        owner = insertUser("sub-ape-owner", "ORG_MEMBER");
        decider = insertUser("sub-ape-planner", "PLANNER");
    }

    // ---- 인증 ---------------------------------------------------------------------

    @Test
    void 서비스_키로만_사용자_대신_없이_읽는다() throws Exception {
        // 사람 로그인(경영기획이라도) 403
        mockMvc.perform(get(PATH).with(loggedIn(decider))).andExpect(status().isForbidden());
        // 서비스가 사용자를 대신해 부르면 403(남의 결정까지 보이는 길이므로 대리와 섞지 않는다)
        mockMvc.perform(get(PATH).header("X-Service-Key", KEY).header("X-On-Behalf-Of", String.valueOf(owner)))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("확정 이벤트 조회는 사용자를 대신하지 않습니다."));
        // 쓰기 메서드 403, 알림 전용 키 403
        mockMvc.perform(post(PATH).header("X-Service-Key", KEY).with(csrf())).andExpect(status().isForbidden());
        mockMvc.perform(get(PATH).header("X-Service-Key", RELAY_KEY)).andExpect(status().isForbidden());
        // 키 없음 401, 틀린 키 401
        mockMvc.perform(get(PATH)).andExpect(status().isUnauthorized());
        mockMvc.perform(get(PATH).header("X-Service-Key", "wrong")).andExpect(status().isUnauthorized());

        mockMvc.perform(get(PATH).param("decided_after", SINCE).header("X-Service-Key", KEY))
                .andExpect(status().isOk());
    }

    @Test
    void 서비스_키로_다른_사람의_제안_본문은_여전히_볼_수_없다() throws Exception {
        long id = decided("SUBMIT_REASON", "CONFIRMED", "2099-01-02T00:00:00Z", "{}", "{\"gap_reason_id\": 7}");
        // 이벤트를 읽을 수 있다고 제안 한 건 조회가 열리지는 않는다(대신할 사용자 없음 → 401)
        mockMvc.perform(get("/api/v1/agent-proposals/" + id).header("X-Service-Key", KEY))
                .andExpect(status().isUnauthorized());
    }

    // ---- 내용 ---------------------------------------------------------------------

    @Test
    void 결정된_제안만_결정_순서로_ID와_결과만_돌려준다() throws Exception {
        long hold = decided("AGGREGATE_DECISION", "CONFIRMED", "2099-01-03T00:00:00Z",
                "{\"decision\": \"HOLD\", \"blockers\": [{\"ledger_id\": \"31\", \"reason\": \"갭 미소명\"},"
                        + " {\"ledger_id\": 12}, {\"ledger_id\": \"31\"}]}",
                "{\"recorded_only\": true}");
        long submit = decided("SUBMIT_REASON", "CONFIRMED", "2099-01-02T00:00:00Z",
                "{\"content\": \"외주비 계약 해지로 감소했습니다.\"}", "{\"gap_reason_id\": \"77\"}");
        long reject = decided("REVIEW_DECISION", "FAILED", "2099-01-04T00:00:00Z",
                "{\"decision\": \"REJECT\", \"comment\": \"근거 부족\"}", "{\"error\": \"CONFLICT\"}");
        pendingProposal();

        JsonNode body = events(SINCE, null);

        assertThat(ids(body)).containsExactly(submit, hold, reject);
        JsonNode s = body.get(0);
        assertThat(s.get("agent_proposal_kind").asString()).isEqualTo("SUBMIT_REASON");
        assertThat(s.get("agent_proposal_status").asString()).isEqualTo("CONFIRMED");
        assertThat(s.get("owner_app_user_id").asLong()).isEqualTo(owner);
        assertThat(s.get("decided_by_app_user_id").asLong()).isEqualTo(decider);
        assertThat(s.get("gap_reason_id").asLong()).isEqualTo(77);
        assertThat(s.get("decision").isNull()).isTrue();
        assertThat(s.get("blocker_ledger_ids").isNull()).isTrue();

        JsonNode h = body.get(1);
        assertThat(h.get("decision").asString()).isEqualTo("HOLD");
        List<Long> ledgers = new ArrayList<>();
        h.get("blocker_ledger_ids").forEach(x -> ledgers.add(x.asLong()));
        assertThat(ledgers).containsExactly(12L, 31L);
        // ID는 bigint를 정밀도 손실 없이 문자열로(명세 공통 규칙)
        assertThat(s.get("agent_proposal_id").isString()).isTrue();
        assertThat(h.get("blocker_ledger_ids").get(0).isString()).isTrue();
        assertThat(body.get(2).get("decision").asString()).isEqualTo("REJECT");

        // 요약·본문·사유·결과 원문은 내지 않는다
        String raw = body.toString();
        assertThat(raw).doesNotContain("외주비", "근거 부족", "갭 미소명", "시험 요약", "recorded_only", "payload");
    }

    @Test
    void 결정_시각_뒤만_돌려주고_limit만큼_자른다() throws Exception {
        long first = decided("SUBMIT_REASON", "CONFIRMED", "2099-01-02T00:00:00Z", "{}", "{}");
        long second = decided("SUBMIT_REASON", "DISCARDED", "2099-01-02T00:00:01Z", "{}", null);
        long third = decided("SUBMIT_REASON", "CONFIRMED", "2099-01-02T00:00:02Z", "{}", "{}");

        assertThat(ids(events(SINCE, 2))).containsExactly(first, second);
        // 경계 시각과 같은 것은 빼고 그 뒤만(시간대를 붙여 보내도 된다)
        assertThat(ids(events("2099-01-02T09:00:01+09:00", null))).containsExactly(third);
    }

    @Test
    void limit와_시각_형식이_틀리면_400() throws Exception {
        mockMvc.perform(get(PATH).param("limit", "0").header("X-Service-Key", KEY)).andExpect(status().isBadRequest());
        mockMvc.perform(get(PATH).param("limit", "501").header("X-Service-Key", KEY)).andExpect(status().isBadRequest());
        mockMvc.perform(get(PATH).param("decided_after", "어제").header("X-Service-Key", KEY))
                .andExpect(status().isBadRequest());
    }

    // ---- 도우미 --------------------------------------------------------------------

    private JsonNode events(String since, Integer limit) throws Exception {
        var request = get(PATH).param("decided_after", since).header("X-Service-Key", KEY);
        if (limit != null) {
            request = request.param("limit", String.valueOf(limit));
        }
        String body = mockMvc.perform(request).andExpect(status().isOk()).andReturn().getResponse()
                .getContentAsString();
        return jsonMapper.readTree(body).get("data");
    }

    private static List<Long> ids(JsonNode data) {
        List<Long> ids = new ArrayList<>();
        data.forEach(x -> ids.add(x.get("agent_proposal_id").asLong()));
        return ids;
    }

    private long decided(String kind, String status, String decidedAt, String finalPayload, String result) {
        return jdbc.queryForObject("""
                insert into agent_proposals (agent_proposal_kind, agent_proposal_status, owner_app_user_id,
                    agent_proposal_proposed_by, agent_proposal_summary, agent_proposal_payload,
                    agent_proposal_final_payload, agent_proposal_result, agent_proposal_decided_at,
                    decided_by_app_user_id)
                values (?, ?, ?, 'ax-mcp/test', '시험 요약', '{}'::jsonb, ?::jsonb, ?::jsonb, ?::timestamptz, ?)
                returning agent_proposal_id
                """, Long.class, kind, status, owner, finalPayload, result, decidedAt, decider);
    }

    private void pendingProposal() {
        jdbc.update("""
                insert into agent_proposals (agent_proposal_kind, owner_app_user_id, agent_proposal_proposed_by,
                    agent_proposal_summary, agent_proposal_payload)
                values ('SUBMIT_REASON', ?, 'ax-mcp/test', '시험 요약', '{}'::jsonb)
                """, owner);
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
