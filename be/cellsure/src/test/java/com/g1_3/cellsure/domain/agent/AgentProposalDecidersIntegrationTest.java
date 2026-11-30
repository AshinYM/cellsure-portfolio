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
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * PingPong 계약 A(11/27 PM): 제안은 정·부 2인이 확정한다. 부서 제안(SUBMIT_REASON)은 그 버전 원장 조직의 활성 PRIMARY·BACKUP,
 * 기획 제안(REVIEW_DECISION·AGGREGATE_DECISION)은 활성 경영기획이 보고 확정·버린다. 권한이 없으면 404(존재 숨김).
 * AGGREGATE_DECISION CONFIRM 확정은 회차를 마감한다(계약 B). 실제 DB, 시험마다 롤백.
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class AgentProposalDecidersIntegrationTest {

    static final String KEY = "test-service-key";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;

    long planner;
    long otherPlanner;
    long primary;
    long backup;
    long inactiveBackup;
    long otherPrimary;
    long cycle;
    long version;

    @BeforeEach
    void setUp() {
        planner = user("sub-dc-planner", "PLANNER");
        otherPlanner = user("sub-dc-planner2", "PLANNER");
        primary = user("sub-dc-primary", "ORG_MEMBER");
        backup = user("sub-dc-backup", "ORG_MEMBER");
        inactiveBackup = user("sub-dc-backup-off", "ORG_MEMBER");
        otherPrimary = user("sub-dc-other", "ORG_MEMBER");
        long organization = organization("IT-DC-ORG");
        long otherOrganization = organization("IT-DC-OTHER");
        member(organization, primary, "PRIMARY", true);
        member(organization, backup, "BACKUP", true);
        member(organization, inactiveBackup, "BACKUP", false);
        member(otherOrganization, otherPrimary, "PRIMARY", true);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990600, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 6, 1), policy);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-DC', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT') returning ledger_id
                """, Long.class, organization, template);
        long asset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/dc.xlsx', 'dc.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, planner);
        // 경영기획이 직접 올린 버전(자기 승인 금지 시험용)
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, 1, '', 'PENDING_REVIEW', ?) returning document_version_id
                """, Long.class, ledger, asset, planner);
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, '{}'::jsonb, 'CONFIRMED', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, planner);
        jdbc.update("""
                insert into parse_runs (document_version_id, template_revision_id, parse_run_parser_version,
                    parse_run_status, parse_run_started_at, parse_run_completed_at)
                values (?, ?, 'it', 'SUCCEEDED', now(), now())
                """, version, revision);
    }

    // ---- 부서 제안 ------------------------------------------------------------------

    @Test
    void 부서_제안은_같은_조직_BACKUP이_보고_버릴_수_있다() throws Exception {
        long id = create(primary, reasonProposal());

        mockMvc.perform(get("/api/v1/agent-proposals/" + id).with(loggedIn(backup))).andExpect(status().isOk());
        decide(backup, id, "discard").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("DISCARDED"))
                .andExpect(jsonPath("$.data.decided_by_app_user_id").value(String.valueOf(backup)))
                .andExpect(jsonPath("$.data.owner_app_user_id").value(String.valueOf(primary)));
    }

    @Test
    void 부서_제안을_BACKUP이_확정하면_확정자는_BACKUP이다() throws Exception {
        long id = create(primary, reasonProposal());

        // 없는 갭 셀이라 실행은 업무 규칙으로 실패하지만, 권한은 통과해 실패와 확정자가 남는다.
        decide(backup, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("FAILED"))
                .andExpect(jsonPath("$.data.decided_by_app_user_id").value(String.valueOf(backup)));
    }

    @Test
    void 비활성_BACKUP과_다른_조직_PRIMARY와_경영기획은_부서_제안을_볼_수_없다() throws Exception {
        long id = create(primary, reasonProposal());

        for (long outsider : List.of(inactiveBackup, otherPrimary, planner)) {
            mockMvc.perform(get("/api/v1/agent-proposals/" + id).with(loggedIn(outsider)))
                    .andExpect(status().isNotFound());
            decide(outsider, id, "confirm").andExpect(status().isNotFound());
        }
        assertThat(statusOf(id)).isEqualTo("PENDING");
    }

    // ---- 기획 제안 ------------------------------------------------------------------

    @Test
    void 기획_제안은_다른_경영기획이_확정할_수_있고_부서_사용자는_404다() throws Exception {
        long id = create(planner, aggregateProposal("HOLD"));

        decide(primary, id, "confirm").andExpect(status().isNotFound());
        decide(otherPlanner, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("CONFIRMED"))
                .andExpect(jsonPath("$.data.agent_proposal_result.recorded_only").value(true))
                .andExpect(jsonPath("$.data.decided_by_app_user_id").value(String.valueOf(otherPlanner)));
        assertThat(cycleStatus()).isEqualTo("OPEN");
    }

    @Test
    void 집계_확정_CONFIRM을_확정하면_회차가_마감되고_결과에_상태가_남는다() throws Exception {
        long id = create(planner, aggregateProposal("CONFIRM"));

        decide(otherPlanner, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("CONFIRMED"))
                .andExpect(jsonPath("$.data.agent_proposal_result.collection_cycle_status").value("CLOSED"));

        assertThat(cycleStatus()).isEqualTo("CLOSED");
        assertThat(jdbc.queryForObject("select closed_by_app_user_id from collection_cycles where collection_cycle_id = ?",
                Long.class, cycle)).isEqualTo(otherPlanner);
    }

    @Test
    void 승인본_이후_검토대기본이_생기면_집계_확정으로_회차를_마감하지_않는다() throws Exception {
        long ledger = jdbc.queryForObject("select ledger_id from document_versions where document_version_id = ?",
                Long.class, version);
        long target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        jdbc.update("""
                update document_versions set cycle_target_id = ?, document_version_workflow_status = 'APPROVED'
                where document_version_id = ?
                """, target, version);
        long id = create(planner, aggregateProposal("CONFIRM"));
        jdbc.update("""
                insert into document_versions (ledger_id, file_asset_id, cycle_target_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                select ledger_id, file_asset_id, cycle_target_id, 2, '', 'PENDING_REVIEW', app_user_id
                from document_versions where document_version_id = ?
                """, version);

        decide(otherPlanner, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("FAILED"))
                .andExpect(jsonPath("$.data.agent_proposal_result.error").value("CONFLICT"));
        assertThat(cycleStatus()).isEqualTo("OPEN");
    }

    @Test
    void 이미_마감된_회차의_CONFIRM_제안을_확정하면_실패와_이유가_남는다() throws Exception {
        long id = create(planner, aggregateProposal("CONFIRM"));
        jdbc.update("""
                update collection_cycles set collection_cycle_status = 'CLOSED', collection_cycle_closed_at = now()
                where collection_cycle_id = ?
                """, cycle);

        decide(otherPlanner, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("FAILED"))
                .andExpect(jsonPath("$.data.agent_proposal_result.error").value("CONFLICT"));
    }

    @Test
    void 확정자가_그_버전을_올린_사람이면_승인_확정은_자기_승인_금지로_실패한다() throws Exception {
        long id = create(otherPlanner, Map.of("agent_proposal_kind", "REVIEW_DECISION",
                "agent_proposal_summary", "승인 제안",
                "agent_proposal_payload", Map.of("document_version_id", version, "decision", "APPROVE", "content", "승인")));

        decide(planner, id, "confirm").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.agent_proposal_status").value("FAILED"))
                .andExpect(jsonPath("$.data.agent_proposal_result.error").value("SELF_REVIEW_FORBIDDEN"));
    }

    // ---- 목록 ---------------------------------------------------------------------

    @Test
    void team_목록에는_내가_확정할_수_있는_제안만_mine은_내가_받은_제안만_나온다() throws Exception {
        long reason = create(primary, reasonProposal());
        long aggregate = create(planner, aggregateProposal("HOLD"));

        assertThat(ids(backup, "team")).containsExactly(reason);
        assertThat(ids(otherPrimary, "team")).isEmpty();
        assertThat(ids(otherPlanner, "team")).containsExactly(aggregate);
        assertThat(ids(otherPlanner, null)).isEmpty();          // 기본값 mine
        assertThat(ids(planner, "mine")).containsExactly(aggregate);
        mockMvc.perform(get("/api/v1/agent-proposals?scope=all").with(loggedIn(planner)))
                .andExpect(status().isBadRequest());
    }

    // ---- 도우미 ------------------------------------------------------------------

    private Map<String, Object> reasonProposal() {
        return Map.of("agent_proposal_kind", "SUBMIT_REASON", "agent_proposal_summary", "소명 초안",
                "agent_proposal_payload", Map.of("document_version_id", version, "content", "환율 영향",
                        "gap_cell_ids", List.of(999999999L)));
    }

    private Map<String, Object> aggregateProposal(String decision) {
        return Map.of("agent_proposal_kind", "AGGREGATE_DECISION", "agent_proposal_summary", "집계 " + decision,
                "agent_proposal_payload", Map.of("collection_cycle_id", cycle, "decision", decision,
                        "content", "6월 집계"));
    }

    private long create(long onBehalfOf, Map<String, Object> body) throws Exception {
        String response = mockMvc.perform(post("/api/v1/agent-proposals").header("X-Service-Key", KEY)
                        .header("X-On-Behalf-Of", String.valueOf(onBehalfOf))
                        .contentType("application/json").content(jsonMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(response).at("/data/agent_proposal_id").asLong();
    }

    private ResultActions decide(long actor, long id, String action) throws Exception {
        return mockMvc.perform(post("/api/v1/agent-proposals/" + id + "/" + action).with(loggedIn(actor)).with(csrf())
                .contentType("application/json").content("{}"));
    }

    private List<Long> ids(long actor, String scope) throws Exception {
        String url = "/api/v1/agent-proposals" + (scope == null ? "" : "?scope=" + scope);
        String response = mockMvc.perform(get(url).with(loggedIn(actor))).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        JsonNode data = jsonMapper.readTree(response).get("data");
        return data.valueStream().map(n -> n.get("agent_proposal_id").asLong()).toList();
    }

    private String statusOf(long id) {
        return jdbc.queryForObject("select agent_proposal_status from agent_proposals where agent_proposal_id = ?",
                String.class, id);
    }

    private String cycleStatus() {
        return jdbc.queryForObject("select collection_cycle_status from collection_cycles where collection_cycle_id = ?",
                String.class, cycle);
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

    private void member(long organization, long user, String responsibility, boolean active) {
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, ?, ?)
                """, organization, user, responsibility, active);
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }
}
