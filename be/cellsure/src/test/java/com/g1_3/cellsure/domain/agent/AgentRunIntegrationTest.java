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
 * PingPong 계약 C(11/27 PM): UI-16의 대화형 소명 작성·집계 검토 실행 요청 대기열(API-AX-07~11).
 * 사람이 요청을 만들고(PENDING), AX 실행기가 실행 전용 서비스 키로 가져가(RUNNING) 결과를 적는다(SUCCEEDED·FAILED).
 * 알림 중계(API-NT-04·05)와 같은 pull 방식이라 AX가 멈춰도 요청이 사라지지 않는다. 실제 DB, 시험마다 롤백.
 * 같은 행을 두 실행기가 동시에 가져가지 않는 것은 AgentRunQueueConcurrencyIntegrationTest에서 본다.
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "ax-run:f9a943cf40e03d51b0b75f265bc5243c29b610ce75ee49bc94fcb855ab66eaeb",
        "cellsure.auth.agent-run-services=ax-run"})
@AutoConfigureMockMvc
@Transactional
class AgentRunIntegrationTest {

    static final String MCP_KEY = "test-service-key";
    static final String RUN_KEY = "test-run-key";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;

    long planner;
    long primary;
    long otherPrimary;
    long cycle;
    long version;

    @BeforeEach
    void setUp() {
        // 다른 시험이 남긴 대기 요청이 큐에 섞이지 않게 비운다(이 시험 트랜잭션 안이라 끝나면 되돌린다).
        jdbc.update("update agent_runs set agent_run_status = 'FAILED', agent_run_finished_at = now()"
                + " where agent_run_status in ('PENDING', 'RUNNING')");
        planner = user("sub-run-planner", "PLANNER");
        primary = user("sub-run-primary", "ORG_MEMBER");
        otherPrimary = user("sub-run-other", "ORG_MEMBER");
        long organization = organization("IT-RUN-ORG");
        member(organization, primary);
        member(organization("IT-RUN-OTHER"), otherPrimary);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990900, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 10, 1), policy);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-RUN', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT') returning ledger_id
                """, Long.class, organization, template);
        long target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        long asset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/run.xlsx', 'run.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, primary);
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, cycle_target_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, ?, 1, '', 'PENDING_REVIEW', ?) returning document_version_id
                """, Long.class, ledger, asset, target, primary);
    }

    // ---- 요청 만들기(API-AX-07) ----------------------------------------------------

    @Test
    void 조직_담당자가_소명_초안을_요청하면_PENDING으로_만들어지고_감사에는_내용이_없다() throws Exception {
        JsonNode run = created(primary, draft("환율 영향으로 소명 초안을 써 줘"));

        assertThat(run.get("agent_run_status").asString()).isEqualTo("PENDING");
        assertThat(run.get("agent_run_attempt_count").asInt()).isZero();
        assertThat(run.get("agent_run_message").asString()).isEqualTo("환율 영향으로 소명 초안을 써 줘");
        assertThat(jdbc.queryForMap("""
                select audit_event_target_type, audit_event_redacted_detail from audit_events
                where audit_event_action = 'AGENT_RUN_REQUESTED' and audit_event_target_key = ?
                """, run.get("agent_run_id").asString()))
                .containsEntry("audit_event_target_type", "AGENT_RUN").containsEntry("audit_event_redacted_detail", null);
    }

    @Test
    void 다른_조직_버전이면_404_마감_회차면_409_본문이_2001자면_400이다() throws Exception {
        request(otherPrimary, draft("초안")).andExpect(status().isNotFound());
        request(primary, draft("가".repeat(2001))).andExpect(status().isBadRequest());
        jdbc.update("""
                update collection_cycles set collection_cycle_status = 'CLOSED', collection_cycle_closed_at = now()
                where collection_cycle_id = ?
                """, cycle);
        request(primary, draft("초안")).andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value("마감된 회차입니다"))
                .andExpect(jsonPath("$.error.details[0].reason").value("CYCLE_CLOSED"));
        request(planner, Map.of("agent_run_kind", "REVIEW_AGGREGATE", "collection_cycle_id", cycle,
                "message", "집계 검토")).andExpect(status().isConflict());
    }

    @Test
    void 종류마다_필요한_대상과_역할을_확인한다() throws Exception {
        request(primary, Map.of("agent_run_kind", "DRAFT_REASON", "message", "x")).andExpect(status().isBadRequest());
        request(primary, Map.of("agent_run_kind", "REVIEW_AGGREGATE", "collection_cycle_id", cycle, "message", "x"))
                .andExpect(status().isForbidden());
        request(planner, Map.of("agent_run_kind", "REVIEW_REASONS", "document_version_id", version, "message", "검토"))
                .andExpect(status().isCreated());
        request(planner, Map.of("agent_run_kind", "ASK", "message", "이번 달 갭 요약")).andExpect(status().isCreated());
        request(planner, Map.of("agent_run_kind", "PLAY", "message", "x")).andExpect(status().isBadRequest());
    }

    @Test
    void 서비스_키는_요청을_만들_수_없고_사람_세션은_큐를_읽을_수_없다() throws Exception {
        mockMvc.perform(post("/api/v1/agent-runs").header("X-Service-Key", MCP_KEY)
                        .header("X-On-Behalf-Of", String.valueOf(primary)).contentType("application/json")
                        .content(json(draft("초안"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/agent-runs/queue").with(loggedIn(planner))).andExpect(status().isForbidden());
        // 실행 전용이 아닌 서비스 키도 큐는 못 읽는다.
        mockMvc.perform(get("/api/v1/agent-runs/queue").header("X-Service-Key", MCP_KEY)).andExpect(status().isForbidden());
        // 실행 전용 키는 큐·결과 기록 말고는 못 쓰고, 사용자를 대신하지 않는다.
        mockMvc.perform(get("/api/v1/agent-proposals").header("X-Service-Key", RUN_KEY)).andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/agent-runs/queue").header("X-Service-Key", RUN_KEY)
                .header("X-On-Behalf-Of", String.valueOf(primary))).andExpect(status().isForbidden());
    }

    @Test
    void 이어_묻기는_내_이전_실행에만_붙일_수_있다() throws Exception {
        long mine = created(primary, draft("초안")).get("agent_run_id").asLong();
        long others = created(planner, Map.of("agent_run_kind", "ASK", "message", "질문")).get("agent_run_id").asLong();

        Map<String, Object> followUp = new HashMap<>(draft("조금 더 짧게"));
        followUp.put("parent_agent_run_id", mine);
        request(primary, followUp).andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.parent_agent_run_id").value(String.valueOf(mine)));
        followUp.put("parent_agent_run_id", others);
        request(primary, followUp).andExpect(status().isNotFound());
    }

    // ---- 조회(API-AX-08·09) ---------------------------------------------------------

    @Test
    void 내_요청만_최신_순으로_보고_남의_요청은_404다() throws Exception {
        long first = created(primary, draft("첫째")).get("agent_run_id").asLong();
        long second = created(primary, draft("둘째")).get("agent_run_id").asLong();
        long others = created(planner, Map.of("agent_run_kind", "ASK", "message", "질문")).get("agent_run_id").asLong();

        mockMvc.perform(get("/api/v1/agent-runs?page_size=1").with(loggedIn(primary)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].agent_run_id").value(String.valueOf(second)))
                .andExpect(jsonPath("$.meta.next_cursor").value(String.valueOf(second)));
        mockMvc.perform(get("/api/v1/agent-runs?cursor=" + second).with(loggedIn(primary)))
                .andExpect(jsonPath("$.data[0].agent_run_id").value(String.valueOf(first)));
        mockMvc.perform(get("/api/v1/agent-runs/" + others).with(loggedIn(primary))).andExpect(status().isNotFound());
    }

    // ---- 큐·결과(API-AX-10·11) ------------------------------------------------------

    @Test
    void 큐는_PENDING을_RUNNING으로_잠그며_가져가고_결과를_기록하면_요청자가_본다() throws Exception {
        long id = created(primary, draft("초안")).get("agent_run_id").asLong();

        JsonNode item = queue().get(0);
        assertThat(item.get("agent_run_id").asLong()).isEqualTo(id);
        assertThat(item.get("agent_run_kind").asString()).isEqualTo("DRAFT_REASON");
        assertThat(item.get("requester_app_user_id").asLong()).isEqualTo(primary);
        assertThat(item.get("message").asString()).isEqualTo("초안");
        assertThat(item.get("attempt_count").asInt()).isEqualTo(1);
        assertThat(queue()).isEmpty();   // 잠긴 것은 다시 나오지 않는다

        result(id, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "초안을 만들었습니다.", "agent_proposal_ids", List.of(71, 72)))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/v1/agent-runs/" + id).with(loggedIn(primary)))
                .andExpect(jsonPath("$.data.agent_run_status").value("SUCCEEDED"))
                .andExpect(jsonPath("$.data.agent_run_reply_text").value("초안을 만들었습니다."))
                .andExpect(jsonPath("$.data.agent_proposal_ids[1]").value("72"))
                .andExpect(jsonPath("$.data.agent_run_finished_at").isNotEmpty());
        // 이미 끝난 실행에 결과를 다시 보내면 409
        result(id, Map.of("status", "FAILED", "error_code", "X")).andExpect(status().isConflict());
    }

    @Test
    void 잠근_지_5분_넘은_실행은_다시_나오고_3번을_넘기면_MAX_ATTEMPTS로_끝난다() throws Exception {
        long id = created(primary, draft("초안")).get("agent_run_id").asLong();
        for (int attempt = 1; attempt <= 3; attempt++) {
            assertThat(queue().get(0).get("attempt_count").asInt()).isEqualTo(attempt);
            jdbc.update("update agent_runs set agent_run_locked_at = now() - interval '6 minutes' where agent_run_id = ?",
                    id);
        }

        assertThat(queue()).isEmpty();
        assertThat(jdbc.queryForMap("select agent_run_status, agent_run_error_code from agent_runs where agent_run_id = ?",
                id)).containsEntry("agent_run_status", "FAILED").containsEntry("agent_run_error_code", "MAX_ATTEMPTS");
    }

    @Test
    void 결과_상태는_SUCCEEDED와_FAILED만_받고_가져가지_않은_실행에는_적을_수_없다() throws Exception {
        long id = created(primary, draft("초안")).get("agent_run_id").asLong();
        result(id, Map.of("status", "SUCCEEDED")).andExpect(status().isConflict());   // 아직 PENDING
        queue();
        result(id, Map.of("status", "DONE")).andExpect(status().isBadRequest());
        result(id, Map.of("status", "SUCCEEDED")).andExpect(status().isBadRequest());
        result(id, Map.of("status", "FAILED", "attempt_count", 1, "error_code", "LLM_TIMEOUT", "error_message", "응답 시간 초과"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_run_status").value("FAILED"))
                .andExpect(jsonPath("$.data.agent_run_error_code").value("LLM_TIMEOUT"));
    }

    @Test
    void 재배정된_실행은_이전_시도의_결과를_거부한다() throws Exception {
        long id = created(primary, draft("초안")).get("agent_run_id").asLong();
        assertThat(queue().get(0).get("attempt_count").asInt()).isEqualTo(1);
        jdbc.update("update agent_runs set agent_run_locked_at = now() - interval '6 minutes' where agent_run_id = ?", id);
        assertThat(queue().get(0).get("attempt_count").asInt()).isEqualTo(2);

        result(id, Map.of("status", "FAILED", "attempt_count", 1)).andExpect(status().isConflict());
        result(id, Map.of("status", "SUCCEEDED", "attempt_count", 2, "reply_text", "두 번째 답"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_run_reply_text").value("두 번째 답"));
    }

    @Test
    void 큐는_요청자의_이전_대화만_오래된_순으로_전달한다() throws Exception {
        long first = created(primary, Map.of("agent_run_kind", "ASK", "message", "첫 질문"))
                .get("agent_run_id").asLong();
        queue();
        result(first, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "첫 답"))
                .andExpect(status().isOk());
        long second = created(primary, Map.of("agent_run_kind", "ASK", "message", "두 번째 질문",
                "parent_agent_run_id", first)).get("agent_run_id").asLong();
        assertThat(queue().get(0).at("/history/0/message").asString()).isEqualTo("첫 질문");
        result(second, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "두 번째 답"))
                .andExpect(status().isOk());

        created(primary, Map.of("agent_run_kind", "ASK", "message", "세 번째 질문", "parent_agent_run_id", second));
        JsonNode history = queue().get(0).get("history");
        assertThat(history.size()).isEqualTo(2);
        assertThat(history.get(0).get("reply_text").asString()).isEqualTo("첫 답");
        assertThat(history.get(1).get("reply_text").asString()).isEqualTo("두 번째 답");
    }

    @Test
    void 큐는_잘못_연결된_다른_사람의_이력을_내보내지_않는다() throws Exception {
        long foreign = created(otherPrimary, Map.of("agent_run_kind", "ASK", "message", "다른 사람의 질문"))
                .get("agent_run_id").asLong();
        queue();
        long child = created(primary, Map.of("agent_run_kind", "ASK", "message", "내 질문"))
                .get("agent_run_id").asLong();
        jdbc.update("update agent_runs set parent_agent_run_id = ? where agent_run_id = ?", foreign, child);

        JsonNode item = queue().get(0);
        assertThat(item.get("agent_run_id").asLong()).isEqualTo(child);
        assertThat(item.get("history").size()).isZero();
    }

    @Test
    void 큐는_성공한_같은_대상_부모까지만_이력을_전달한다() throws Exception {
        for (String mismatch : List.of("FAILED", "VERSION", "CYCLE")) {
            long parent = created(primary, Map.of("agent_run_kind", "ASK", "message", "부모 질문"))
                    .get("agent_run_id").asLong();
            queue();
            result(parent, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "부모 답"))
                    .andExpect(status().isOk());
            long child = created(primary, Map.of("agent_run_kind", "ASK", "message", "새 질문"))
                    .get("agent_run_id").asLong();
            jdbc.update("update agent_runs set parent_agent_run_id = ? where agent_run_id = ?", parent, child);
            if (mismatch.equals("FAILED")) {
                jdbc.update("update agent_runs set agent_run_status = 'FAILED' where agent_run_id = ?", parent);
            } else if (mismatch.equals("VERSION")) {
                jdbc.update("update agent_runs set document_version_id = ? where agent_run_id = ?", version, parent);
            } else {
                jdbc.update("update agent_runs set collection_cycle_id = ? where agent_run_id = ?", cycle, parent);
            }
            assertThat(queue().get(0).get("history").size()).as(mismatch).isZero();
            result(child, Map.of("status", "FAILED", "attempt_count", 1)).andExpect(status().isOk());
        }
    }

    @Test
    void 큐는_이력_중간에_다른_대상을_만나면_체인을_끊는다() throws Exception {
        long first = created(primary, Map.of("agent_run_kind", "ASK", "message", "다른 대상 질문"))
                .get("agent_run_id").asLong();
        queue();
        result(first, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "첫 답"))
                .andExpect(status().isOk());
        long second = created(primary, Map.of("agent_run_kind", "ASK", "document_version_id", version,
                "message", "같은 대상 질문", "parent_agent_run_id", first)).get("agent_run_id").asLong();
        queue();
        result(second, Map.of("status", "SUCCEEDED", "attempt_count", 1, "reply_text", "두 번째 답"))
                .andExpect(status().isOk());
        created(primary, Map.of("agent_run_kind", "ASK", "document_version_id", version,
                "message", "이어 묻기", "parent_agent_run_id", second));
        JsonNode history = queue().get(0).get("history");
        assertThat(history.size()).isEqualTo(1);
        assertThat(history.get(0).get("message").asString()).isEqualTo("같은 대상 질문");
    }

    // ---- 도우미 ------------------------------------------------------------------

    private Map<String, Object> draft(String message) {
        return Map.of("agent_run_kind", "DRAFT_REASON", "document_version_id", version, "message", message);
    }

    private ResultActions request(long actor, Map<String, Object> body) throws Exception {
        return mockMvc.perform(post("/api/v1/agent-runs").with(loggedIn(actor)).with(csrf())
                .contentType("application/json").content(json(body)));
    }

    private JsonNode created(long actor, Map<String, Object> body) throws Exception {
        String response = request(actor, body).andExpect(status().isCreated()).andReturn().getResponse()
                .getContentAsString();
        return jsonMapper.readTree(response).get("data");
    }

    private JsonNode queue() throws Exception {
        String response = mockMvc.perform(get("/api/v1/agent-runs/queue?limit=10").header("X-Service-Key", RUN_KEY))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(response).get("data");
    }

    private ResultActions result(long id, Map<String, Object> body) throws Exception {
        return mockMvc.perform(post("/api/v1/agent-runs/" + id + "/result").header("X-Service-Key", RUN_KEY)
                .contentType("application/json").content(json(body)));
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

    private long organization(String key) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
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
