package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResponse;
import com.g1_3.cellsure.domain.notification.service.NotificationRelayService;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.ProposalRecipient;

import tools.jackson.databind.json.JsonMapper;

/**
 * PingPong 계약 D(11/27 PM): 제안이 생기면 확정할 수 있는 사람 전원에게 AGENT_PROPOSAL 알림 요청을 남긴다.
 * 부서 제안은 그 조직 활성 PRIMARY·BACKUP, 기획 제안은 활성 경영기획. 멱등키 agent_proposal:{id}:{app_user_id}.
 * 알림 중계(API-NT-04)는 이 종류도 내주고 agent_proposal_id·recipient_app_user_id를 싣는다. 실제 DB, 시험마다 롤백.
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class AgentProposalNotificationIntegrationTest {

    static final String KEY = "test-service-key";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;
    @Autowired NotificationService notificationService;
    @Autowired NotificationRelayService relayService;

    long planner;
    long otherPlanner;
    long inactivePlanner;
    long primary;
    long backup;
    long inactiveBackup;
    long cycle;
    long version;

    @BeforeEach
    void setUp() {
        // 다른 시험·시드가 남긴 경영기획이 있어도 이 시험의 수신자만 세도록 2099년 대상만 본다.
        planner = user("sub-nt-planner", "PLANNER", true);
        otherPlanner = user("sub-nt-planner2", "PLANNER", true);
        inactivePlanner = user("sub-nt-planner-off", "PLANNER", false);
        primary = user("sub-nt-primary", "ORG_MEMBER", true);
        backup = user("sub-nt-backup", "ORG_MEMBER", true);
        inactiveBackup = user("sub-nt-backup-off", "ORG_MEMBER", true);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-NT-ORG', 'TEAM', '조직NT') returning organization_id
                """, Long.class);
        member(organization, primary, "PRIMARY", true);
        member(organization, backup, "BACKUP", true);
        member(organization, inactiveBackup, "BACKUP", false);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990800, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2099, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 8, 1), policy);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-NT', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT') returning ledger_id
                """, Long.class, organization, template);
        long asset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/nt.xlsx', 'nt.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, primary);
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, 1, '', 'PENDING_REVIEW', ?) returning document_version_id
                """, Long.class, ledger, asset, primary);
    }

    @Test
    void 부서_제안이_생기면_그_조직_활성_PRIMARY와_BACKUP에게_한_건씩_알림을_요청한다() throws Exception {
        long id = create(primary, Map.of("agent_proposal_kind", "SUBMIT_REASON", "agent_proposal_summary", "소명 초안",
                "agent_proposal_payload", Map.of("document_version_id", version, "content", "환율 영향",
                        "gap_cell_ids", List.of(1))));

        assertThat(jdbc.queryForList("""
                select recipient_app_user_id from notifications
                where agent_proposal_id = ? and notification_kind = 'AGENT_PROPOSAL' and notification_status = 'PENDING'
                  and document_version_id = ? and organization_member_id is not null
                order by recipient_app_user_id
                """, Long.class, id, version)).containsExactly(primary, backup);
        assertThat(jdbc.queryForObject("""
                select notification_idempotency_key from notifications where agent_proposal_id = ? and recipient_app_user_id = ?
                """, String.class, id, backup)).isEqualTo("agent_proposal:" + id + ":" + backup);
    }

    @Test
    void 같은_제안으로_다시_요청해도_알림은_늘지_않는다() throws Exception {
        long id = create(primary, Map.of("agent_proposal_kind", "SUBMIT_REASON", "agent_proposal_summary", "소명 초안",
                "agent_proposal_payload", Map.of("document_version_id", version, "content", "환율 영향",
                        "gap_cell_ids", List.of(1))));

        List<ProposalRecipient> deciders = List.of(new ProposalRecipient(primary, null), new ProposalRecipient(backup, null));
        int created = notificationService.requestAgentProposal(id, version, deciders, OffsetDateTime.now());

        assertThat(created).isZero();
        assertThat(countFor(id)).isEqualTo(2);
    }

    @Test
    void 기획_제안이_생기면_활성_경영기획_각각에게_버전_없이도_알림을_요청한다() throws Exception {
        long id = create(planner, Map.of("agent_proposal_kind", "AGGREGATE_DECISION", "agent_proposal_summary", "집계",
                "agent_proposal_payload", Map.of("collection_cycle_id", cycle, "decision", "HOLD", "content", "보류")));

        List<Long> recipients = jdbc.queryForList("""
                select recipient_app_user_id from notifications
                where agent_proposal_id = ? and document_version_id is null and organization_member_id is null
                """, Long.class, id);
        assertThat(recipients).contains(planner, otherPlanner).doesNotContain(inactivePlanner, primary, backup);
        assertThat(recipients).doesNotHaveDuplicates();
    }

    @Test
    void 알림_중계는_제안_알림에_제안_ID와_받는_사용자를_싣는다() throws Exception {
        long id = create(planner, Map.of("agent_proposal_kind", "AGGREGATE_DECISION", "agent_proposal_summary", "집계",
                "agent_proposal_payload", Map.of("collection_cycle_id", cycle, "decision", "HOLD", "content", "보류")));
        // 다른 시험이 남긴 대기 알림보다 먼저 나오게 이 제안 알림만 앞당긴다.
        jdbc.update("update notifications set notification_scheduled_at = now() - interval '10 years' where agent_proposal_id = ?",
                id);

        List<NotificationDeliveryResponse> outbox = relayService.outbox("ax-relay", 100);

        assertThat(outbox).filteredOn(d -> Long.valueOf(id).equals(d.agentProposalId()))
                .extracting(NotificationDeliveryResponse::recipientAppUserId).contains(planner, otherPlanner);
        assertThat(outbox).filteredOn(d -> Long.valueOf(id).equals(d.agentProposalId()))
                .allSatisfy(d -> {
                    assertThat(d.notificationKind()).isEqualTo("AGENT_PROPOSAL");
                    assertThat(d.recipient().appUserId()).isEqualTo(d.recipientAppUserId());
                    assertThat(d.organizationName()).isNull();
                });
    }

    private int countFor(long proposalId) {
        return jdbc.queryForObject("select count(*) from notifications where agent_proposal_id = ?", Integer.class,
                proposalId);
    }

    private long create(long onBehalfOf, Map<String, Object> body) throws Exception {
        String response = mockMvc.perform(post("/api/v1/agent-proposals").header("X-Service-Key", KEY)
                        .header("X-On-Behalf-Of", String.valueOf(onBehalfOf))
                        .contentType("application/json").content(jsonMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(response).at("/data/agent_proposal_id").asLong();
    }

    private long user(String subject, String role, boolean active) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role,
                    app_user_active)
                values (?, ?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role, active);
    }

    private void member(long organization, long user, String responsibility, boolean active) {
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, ?, ?)
                """, organization, user, responsibility, active);
    }
}
