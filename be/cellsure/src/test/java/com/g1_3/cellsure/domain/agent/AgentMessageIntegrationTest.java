package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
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

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * CELL-216: A2A 대화 기록(API-AX-12)과 대화방(API-AX-13·14). ax-mcp("test-service-key")가 기록하고 사람이 읽는다.
 * 대화방 범위는 원장 열람 범위와 같다(경영기획 전체, 담당자는 활성 담당 조직). 회차 대화는 경영기획만.
 * 실제 DB, 시험마다 롤백. 개발 DB의 다른 대화와 섞이지 않게 대화방 목록은 이 시험의 버전·회차만 골라 본다.
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "notify-relay:fad8d25ead4b7045be174f6ca3eacafe9b80a0b4adda71e9b4b0db2dbb42d5c5",
        "cellsure.auth.notification-services=notify-relay"})
@AutoConfigureMockMvc
@Transactional
class AgentMessageIntegrationTest {

    static final String KEY = "test-service-key";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    JsonMapper jsonMapper;

    long planner;
    long primary;
    long outsider;
    long version;
    long otherVersion;
    long cycle;

    @BeforeEach
    void setUp() {
        planner = user("sub-am-planner", "PLANNER");
        primary = user("sub-am-primary", "ORG_MEMBER");
        outsider = user("sub-am-outsider", "ORG_MEMBER");
        long organization = organization("IT-AM-ORG", "시험영업팀");
        long otherOrganization = organization("IT-AM-OTHER", "다른팀");
        member(organization, primary);
        member(otherOrganization, outsider);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990901, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 11, 1), policy);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-AM', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        version = version(organization, template, primary);
        otherVersion = version(otherOrganization, template, outsider);
    }

    // ---- 기록(API-AX-12) -------------------------------------------------------

    @Test
    void 서비스_키로만_사용자_대신_없이_기록한다() throws Exception {
        record(message(version, "REASON_SUBMITTED", "갭 4개에 소명을 달아 제출했어요.")).andExpect(status().isCreated());

        // 사용자 대신, 조회 메서드, 알림 전용 키, 사람 로그인은 안 된다
        mockMvc.perform(post("/api/v1/agent-messages").header("X-Service-Key", KEY)
                        .header("X-On-Behalf-Of", String.valueOf(primary)).contentType("application/json")
                        .content(json(message(version, "X", "본문"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/agent-messages").header("X-Service-Key", KEY)).andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/agent-messages").header("X-Service-Key", "test-relay-key")
                        .contentType("application/json").content(json(message(version, "X", "본문"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/agent-messages").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(json(message(version, "X", "본문"))))
                .andExpect(status().isForbidden());

        String recordedBy = jdbc.queryForObject(
                "select agent_message_recorded_by from agent_messages where document_version_id = ?", String.class, version);
        assertThat(recordedBy).isEqualTo("ax-mcp");   // 누가 기록했는지는 인증이 정한다
    }

    @Test
    void 형식이_틀리면_400_대상이_없으면_404() throws Exception {
        Map<String, Object> both = message(version, "X", "본문");
        both.put("collection_cycle_id", cycle);
        record(both).andExpect(status().isBadRequest());
        record(message(version, "reason submitted", "본문")).andExpect(status().isBadRequest());
        record(message(version, "X", " ")).andExpect(status().isBadRequest());
        record(message(version, "X", "가".repeat(4001))).andExpect(status().isBadRequest());
        record(message(999_999_999L, "X", "본문")).andExpect(status().isNotFound());

        // 다른 버전의 제안은 이 대화에 붙일 수 없다
        Map<String, Object> wrongProposal = message(version, "X", "본문");
        wrongProposal.put("agent_proposal_id", proposal("SUBMIT_REASON", otherVersion, null, "PENDING"));
        record(wrongProposal).andExpect(status().isBadRequest());
    }

    // ---- 대화방(API-AX-13·14) ------------------------------------------------------

    @Test
    void 대화방은_볼_수_있는_범위만_확인할_것이_있는_방이_먼저() throws Exception {
        record(message(version, "REASON_SUBMITTED", "갭 4개에 소명을 달아 제출했어요.")).andExpect(status().isCreated());
        record(message(otherVersion, "REASON_SUBMITTED", "다른 팀 소명")).andExpect(status().isCreated());
        Map<String, Object> hold = message(null, "AGGREGATE_HOLD", "원장 3개가 막고 있어요.");
        hold.put("collection_cycle_id", cycle);
        record(hold).andExpect(status().isCreated());
        // 한 트랜잭션 안이라 now()가 같다. 메시지를 1분 전으로 옮겨 마지막 활동(제안)을 가른다
        jdbc.update("update agent_messages set agent_message_created_at = now() - interval '1 minute'");
        proposal("REVIEW_DECISION", version, null, "PENDING");

        List<JsonNode> mine = mineOnly(threads(planner));
        assertThat(mine).extracting(t -> t.get("thread_kind").asString()).containsExactlyInAnyOrder("VERSION", "VERSION", "CYCLE");
        JsonNode first = mine.get(0);
        assertThat(first.get("document_version_id").asLong()).isEqualTo(version);   // 확인할 것이 있는 방이 먼저
        assertThat(first.get("pending_count").asInt()).isEqualTo(1);
        assertThat(first.get("organization_name").asString()).isEqualTo("시험영업팀");
        assertThat(first.get("last_text").asString()).isEqualTo("시험 요약");   // 마지막 활동은 제안

        // 담당자는 자기 조직 버전만. 경영기획 제안은 확정할 수 없으니 확인 수에 들지 않는다. 회차는 보이지 않는다
        List<JsonNode> primaryThreads = mineOnly(threads(primary));
        assertThat(primaryThreads).hasSize(1);
        assertThat(primaryThreads.get(0).get("document_version_id").asLong()).isEqualTo(version);
        assertThat(primaryThreads.get(0).get("pending_count").asInt()).isZero();
    }

    @Test
    void 대화방_하나는_메시지_시간순과_내가_확정할_수_있는_제안만() throws Exception {
        record(message(version, "REASON_SUBMITTED", "첫 메시지")).andExpect(status().isCreated());
        record(message(version, "REASON_REJECTED", "두 번째 메시지")).andExpect(status().isCreated());
        long submit = proposal("SUBMIT_REASON", version, null, "PENDING");
        long review = proposal("REVIEW_DECISION", version, null, "CONFIRMED");

        JsonNode forPrimary = thread(primary, "version", version).andExpect(status().isOk()).andReturnBody();
        assertThat(texts(forPrimary)).containsExactly("첫 메시지", "두 번째 메시지");
        assertThat(ids(forPrimary.get("proposals"))).containsExactly(submit);   // 검토 결정은 경영기획 것

        JsonNode forPlanner = thread(planner, "version", version).andExpect(status().isOk()).andReturnBody();
        assertThat(ids(forPlanner.get("proposals"))).containsExactly(review);   // 소명 제출은 그 조직 정·부 것

        // 남의 조직 버전은 403(원장 열람 범위와 같다), 회차는 담당자에게 404, 대화가 없는 회차도 404
        thread(outsider, "version", version).andExpect(status().isForbidden());
        thread(primary, "cycle", cycle).andExpect(status().isNotFound());
        thread(planner, "cycle", cycle).andExpect(status().isNotFound());
        thread(planner, "ledger", version).andExpect(status().isNotFound());
    }

    // ---- 도우미 ------------------------------------------------------------------

    private record Response(ResultActions actions, JsonMapper mapper) {
        Response andExpect(org.springframework.test.web.servlet.ResultMatcher matcher) throws Exception {
            actions.andExpect(matcher);
            return this;
        }

        JsonNode andReturnBody() throws Exception {
            return mapper.readTree(actions.andReturn().getResponse().getContentAsString()).get("data");
        }
    }

    private Response thread(long actor, String kind, long id) throws Exception {
        return new Response(mockMvc.perform(get("/api/v1/agent-threads/" + kind + "/" + id).with(loggedIn(actor))),
                jsonMapper);
    }

    private JsonNode threads(long actor) throws Exception {
        return jsonMapper.readTree(mockMvc.perform(get("/api/v1/agent-threads").with(loggedIn(actor)))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString()).get("data");
    }

    /** 개발 DB의 다른 대화방을 빼고 이 시험의 것만(순서 유지) */
    private List<JsonNode> mineOnly(JsonNode threads) {
        List<JsonNode> out = new ArrayList<>();
        threads.forEach(t -> {
            long v = t.get("document_version_id").isNull() ? -1 : t.get("document_version_id").asLong();
            long c = t.get("collection_cycle_id").isNull() ? -1 : t.get("collection_cycle_id").asLong();
            if (v == version || v == otherVersion || c == cycle) {
                out.add(t);
            }
        });
        return out;
    }

    private static List<String> texts(JsonNode detail) {
        List<String> out = new ArrayList<>();
        detail.get("messages").forEach(m -> out.add(m.get("agent_message_text").asString()));
        return out;
    }

    private static List<Long> ids(JsonNode proposals) {
        List<Long> out = new ArrayList<>();
        proposals.forEach(p -> out.add(p.get("agent_proposal_id").asLong()));
        return out;
    }

    private ResultActions record(Map<String, Object> body) throws Exception {
        return mockMvc.perform(post("/api/v1/agent-messages").header("X-Service-Key", KEY)
                .contentType("application/json").content(json(body)));
    }

    private static Map<String, Object> message(Long versionId, String kind, String text) {
        Map<String, Object> body = new HashMap<>();
        if (versionId != null) {
            body.put("document_version_id", versionId);
        }
        body.put("from_agent", "dept-agent/IT");
        body.put("to_agent", "planner-agent");
        body.put("message_kind", kind);
        body.put("message_text", text);
        body.put("a2a_task_id", "task-1");
        return body;
    }

    private long proposal(String kind, Long versionId, Long cycleId, String status) {
        return jdbc.queryForObject("""
                insert into agent_proposals (agent_proposal_kind, agent_proposal_status, owner_app_user_id,
                    agent_proposal_proposed_by, agent_proposal_summary, agent_proposal_payload, document_version_id,
                    collection_cycle_id, agent_proposal_decided_at, decided_by_app_user_id)
                values (?, ?, ?, 'ax-mcp/test', '시험 요약', '{}'::jsonb, ?, ?,
                    case when ? = 'PENDING' then null else now() end, case when ? = 'PENDING' then null else ? end)
                returning agent_proposal_id
                """, Long.class, kind, status, planner, versionId, cycleId, status, status, planner);
    }

    private long version(long organization, long template, long author) {
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, '11월 실적') returning ledger_id
                """, Long.class, organization, template);
        long asset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'am.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/am-" + organization + ".xlsx", author);
        return jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, 3, '', 'PENDING_REVIEW', ?) returning document_version_id
                """, Long.class, ledger, asset, author);
    }

    private String json(Object body) {
        return jsonMapper.writeValueAsString(body);
    }

    private long user(String subject, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role);
    }

    private long organization(String key, String name) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, name);
    }

    private void member(long organization, long user) {
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, 'PRIMARY')
                """, organization, user);
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }
}
