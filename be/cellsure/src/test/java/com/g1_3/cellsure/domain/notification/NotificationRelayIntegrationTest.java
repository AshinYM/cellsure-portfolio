package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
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
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * CELL-205: AX 알림 중계(API-NT-04·05). 실제 보안 설정에 서비스 키 두 개를 등록한다.
 * ax-mcp("test-service-key")는 CELL-198 대리 조회 키, notify-relay("test-relay-key")는 알림 전용 키다.
 * 실제 DB, 시험마다 롤백. 다른 개발 데이터의 대기 알림이 섞이지 않게 시작할 때(같은 트랜잭션 안에서) 모두 SENT로 둔다.
 * 동시에 가져갈 때 서로 다른 알림을 받는지는 NotificationRelayConcurrencyTest(커밋하는 시험)에서 본다.
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "notify-relay:fad8d25ead4b7045be174f6ca3eacafe9b80a0b4adda71e9b4b0db2dbb42d5c5",
        "cellsure.auth.notification-services=notify-relay"})
@AutoConfigureMockMvc
@Transactional
class NotificationRelayIntegrationTest {

    static final String RELAY_KEY = "test-relay-key";
    static final String OTHER_KEY = "test-service-key";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    JsonMapper jsonMapper;

    long planner;
    long recipient;
    long version;
    long member;
    int nextKey;

    @BeforeEach
    void setUp() {
        jdbc.update("update notifications set notification_status = 'SENT' where notification_status in ('PENDING', 'SENDING')");
        planner = insertUser("sub-nr-planner", "PLANNER");
        recipient = insertUser("sub-nr-recipient", "ORG_MEMBER");
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-NR-ORG', 'TEAM', '시험조직') returning organization_id
                """, Long.class);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-NR-TEMPLATE', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT-NR') returning ledger_id
                """, Long.class, organization, template);
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/nr.xlsx', 'nr.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, planner);
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                values (?, ?, 1, '', ?) returning document_version_id
                """, Long.class, ledger, file, planner);
        member = jdbc.queryForObject("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, 'PRIMARY') returning organization_member_id
                """, Long.class, organization, recipient);
    }

    // ---- 인증 ---------------------------------------------------------------------

    @Test
    void 알림_전용_키가_아니면_알림_중계를_쓸_수_없다() throws Exception {
        long id = pending("PING");
        // 사람 로그인(경영기획이라도) 403
        mockMvc.perform(get("/api/v1/notifications/outbox").with(loggedIn(planner))).andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/notifications/" + id + "/delivery").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content(json(sent(2))))
                .andExpect(status().isForbidden());
        // 다른 서비스 키(대리 조회 키) 403. 사용자를 대신해도 마찬가지다
        mockMvc.perform(get("/api/v1/notifications/outbox").header("X-Service-Key", OTHER_KEY)
                        .header("X-On-Behalf-Of", String.valueOf(planner)))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("알림 전용 서비스 키가 아닙니다."));
        // 키 없음 401, 틀린 키 401
        mockMvc.perform(get("/api/v1/notifications/outbox")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/api/v1/notifications/outbox").header("X-Service-Key", "wrong"))
                .andExpect(status().isUnauthorized());
        assertThat(statusOf(id)).isEqualTo("PENDING");
    }

    @Test
    void 알림_전용_키는_알림_중계만_하고_사용자를_대신하지_않는다() throws Exception {
        mockMvc.perform(get("/api/v1/me").header("X-Service-Key", RELAY_KEY))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("알림 전용 서비스 키는 알림 중계만 할 수 있습니다."));
        mockMvc.perform(get("/api/v1/notifications/outbox").header("X-Service-Key", RELAY_KEY)
                        .header("X-On-Behalf-Of", String.valueOf(planner)))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("알림 중계는 사용자를 대신하지 않습니다."));
    }

    // ---- 가져가기(NT-04) ------------------------------------------------------------

    @Test
    void 가져가면_SENDING으로_잠그고_받는_사람과_조직을_준다() throws Exception {
        long id = pending("PING");

        JsonNode data = outbox(null);

        assertThat(data).hasSize(1);
        JsonNode item = data.get(0);
        assertThat(item.at("/notification_id").asLong()).isEqualTo(id);
        assertThat(item.at("/notification_kind").asString()).isEqualTo("PING");
        assertThat(item.at("/notification_status").asString()).isEqualTo("SENDING");
        assertThat(item.at("/notification_row_version").asInt()).isEqualTo(2);
        assertThat(item.at("/document_version_id").asLong()).isEqualTo(version);
        assertThat(item.at("/organization_name").asString()).isEqualTo("시험조직");
        assertThat(item.at("/recipient/app_user_id").asLong()).isEqualTo(recipient);
        assertThat(item.at("/recipient/email").asString()).isEqualTo("sub-nr-recipient@example.com");
        // 잠근 알림은 5분 안에 다시 나오지 않는다
        assertThat(outbox(null)).isEmpty();
    }

    @Test
    void 예정_시각_전이면_가져가지_않고_limit만큼만_가져간다() throws Exception {
        long later = pending("REMINDER");
        jdbc.update("update notifications set notification_scheduled_at = now() + interval '1 minute' where notification_id = ?", later);
        for (int i = 0; i < 3; i++) {
            pending("PING");
        }

        assertThat(outbox(2)).hasSize(2);
        assertThat(outbox(2)).hasSize(1);
        assertThat(statusOf(later)).isEqualTo("PENDING");
        mockMvc.perform(get("/api/v1/notifications/outbox?limit=0").header("X-Service-Key", RELAY_KEY))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/notifications/outbox?limit=101").header("X-Service-Key", RELAY_KEY))
                .andExpect(status().isBadRequest());
    }

    @Test
    void 잠근_뒤_5분_안에_결과가_없으면_다시_가져간다() throws Exception {
        long id = pending("PING");
        outbox(null);
        jdbc.update("update notifications set notification_updated_at = now() - interval '6 minutes' where notification_id = ?", id);

        JsonNode again = outbox(null);

        assertThat(again).hasSize(1);
        assertThat(again.get(0).at("/notification_row_version").asInt()).isEqualTo(3);
        // 앞선 중계기가 늦게 결과를 보내도 새 row_version과 달라 409
        mockMvc.perform(delivery(id, sent(2))).andExpect(status().isConflict());
        mockMvc.perform(delivery(id, sent(3))).andExpect(status().isOk());
    }

    @Test
    void 받는_사람이_비활성이면_돌려주지_않고_FAILED로_끝내며_감사를_남긴다() throws Exception {
        long id = pending("PING");
        jdbc.update("update app_users set app_user_active = false where app_user_id = ?", recipient);

        assertThat(outbox(null)).isEmpty();

        assertThat(statusOf(id)).isEqualTo("FAILED");
        assertThat(attemptsOf(id)).isZero();
        assertThat(auditReason(id, "NOTIFICATION_UNDELIVERABLE")).isEqualTo("RECIPIENT_INACTIVE");
    }

    @Test
    void 확정하거나_버린_제안의_확인_요청_알림은_돌려주지_않고_FAILED로_끝낸다() throws Exception {
        long pendingNotice = proposalNotice("PENDING");
        long discarded = proposalNotice("DISCARDED");
        long confirmed = proposalNotice("CONFIRMED");

        JsonNode items = outbox(null);

        assertThat(items).hasSize(1);
        assertThat(items.get(0).get("notification_id").asString()).isEqualTo(String.valueOf(pendingNotice));
        for (long id : List.of(discarded, confirmed)) {
            assertThat(statusOf(id)).isEqualTo("FAILED");
            assertThat(attemptsOf(id)).isZero();
            assertThat(auditReason(id, "NOTIFICATION_UNDELIVERABLE")).isEqualTo("PROPOSAL_DECIDED");
        }
    }

    // ---- 결과 기록(NT-05) -----------------------------------------------------------

    @Test
    void 보냈으면_SENT와_추적_ID를_기록한다() throws Exception {
        long id = pending("REJECTED");
        outbox(null);
        Map<String, Object> body = sent(2);
        body.put("provider_message_id", "graph-msg-1");

        mockMvc.perform(delivery(id, body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.notification_status").value("SENT"))
                .andExpect(jsonPath("$.data.notification_row_version").value(3))
                .andExpect(jsonPath("$.data.notification_sent_at").isNotEmpty());

        assertThat(jdbc.queryForObject("select notification_provider_message_id from notifications where notification_id = ?",
                String.class, id)).isEqualTo("graph-msg-1");
        // 이미 SENT면 다시 기록할 수 없다
        mockMvc.perform(delivery(id, sent(3))).andExpect(status().isConflict());
    }

    @Test
    void 실패는_3회까지_5분_뒤_다시_보내고_세_번째에_FAILED로_끝난다() throws Exception {
        long id = pending("PING");
        for (int attempt = 1; attempt <= 3; attempt++) {
            JsonNode item = outbox(null).get(0);
            mockMvc.perform(delivery(id, failed(item.at("/notification_row_version").asInt(), true, "TIMEOUT")))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.notification_attempt_count").value(attempt))
                    .andExpect(jsonPath("$.data.notification_status").value(attempt < 3 ? "PENDING" : "FAILED"));
            if (attempt < 3) {
                // 5분 뒤로 미뤘으므로 바로는 나오지 않는다. 시간이 지난 것으로 당겨 다음 시도를 본다
                assertThat(outbox(null)).isEmpty();
                Boolean delayed = jdbc.queryForObject("""
                        select notification_scheduled_at between now() + interval '4 minutes' and now() + interval '6 minutes'
                        from notifications where notification_id = ?
                        """, Boolean.class, id);
                assertThat(delayed).isTrue();
                jdbc.update("update notifications set notification_scheduled_at = now() - interval '1 second' where notification_id = ?", id);
            }
        }
        assertThat(outbox(null)).isEmpty();
        assertThat(jdbc.queryForObject("""
                select count(*) from audit_events
                where audit_event_action = 'NOTIFICATION_DELIVERY_FAILED' and audit_event_target_key = ?
                """, Integer.class, String.valueOf(id))).isEqualTo(3);
    }

    @Test
    void 다시_보낼_수_없는_실패는_바로_FAILED이고_사유는_감사에만_남는다() throws Exception {
        long id = pending("PING");
        outbox(null);

        mockMvc.perform(delivery(id, failed(2, false, "RECIPIENT_NOT_FOUND")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.notification_status").value("FAILED"))
                .andExpect(jsonPath("$.data.notification_attempt_count").value(1));

        JsonNode detail = auditDetail(id, "NOTIFICATION_DELIVERY_FAILED");
        assertThat(detail.at("/failure_reason").asString()).isEqualTo("RECIPIENT_NOT_FOUND");
        assertThat(detail.at("/final").asBoolean()).isTrue();
        assertThat(detail.at("/service").asString()).isEqualTo("notify-relay");
    }

    @Test
    void 결과_요청이_틀리면_400_없으면_404_가져가지_않았으면_409() throws Exception {
        long id = pending("PING");
        mockMvc.perform(delivery(id, sent(1))).andExpect(status().isConflict());   // 아직 PENDING
        outbox(null);
        mockMvc.perform(delivery(id, Map.of("result", "DONE", "notification_row_version", 2)))
                .andExpect(status().isBadRequest());
        mockMvc.perform(delivery(id, Map.of("result", "SENT"))).andExpect(status().isBadRequest());
        Map<String, Object> tooLong = failed(2, true, "x".repeat(501));
        mockMvc.perform(delivery(id, tooLong)).andExpect(status().isBadRequest());
        mockMvc.perform(delivery(999_999_999L, sent(2))).andExpect(status().isNotFound());
        assertThat(statusOf(id)).isEqualTo("SENDING");
    }

    // ---- 도우미 ------------------------------------------------------------------

    private long pending(String kind) {
        return jdbc.queryForObject("""
                insert into notifications (document_version_id, organization_member_id, notification_kind,
                    notification_idempotency_key, notification_status, notification_scheduled_at)
                values (?, ?, ?, ?, 'PENDING', now() - interval '1 second') returning notification_id
                """, Long.class, version, member, kind, "it-nr-" + (++nextKey));
    }

    private long proposalNotice(String proposalStatus) {
        long proposal = jdbc.queryForObject("""
                insert into agent_proposals (agent_proposal_kind, agent_proposal_status, owner_app_user_id,
                    agent_proposal_proposed_by, agent_proposal_summary, agent_proposal_payload, document_version_id,
                    agent_proposal_decided_at, decided_by_app_user_id)
                values ('SUBMIT_REASON', ?, ?, 'ax-mcp/test', '시험 요약', '{}'::jsonb, ?,
                    case when ? = 'PENDING' then null else now() end, case when ? = 'PENDING' then null else ? end)
                returning agent_proposal_id
                """, Long.class, proposalStatus, recipient, version, proposalStatus, proposalStatus, recipient);
        return jdbc.queryForObject("""
                insert into notifications (document_version_id, recipient_app_user_id, agent_proposal_id, notification_kind,
                    notification_idempotency_key, notification_status, notification_scheduled_at)
                values (?, ?, ?, 'AGENT_PROPOSAL', ?, 'PENDING', now() - interval '1 second') returning notification_id
                """, Long.class, version, recipient, proposal, "it-nr-" + (++nextKey));
    }

    private JsonNode outbox(Integer limit) throws Exception {
        String response = mockMvc.perform(get("/api/v1/notifications/outbox" + (limit == null ? "" : "?limit=" + limit))
                        .header("X-Service-Key", RELAY_KEY))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(response).get("data");
    }

    private org.springframework.test.web.servlet.RequestBuilder delivery(long id, Map<String, Object> body) {
        return post("/api/v1/notifications/" + id + "/delivery").header("X-Service-Key", RELAY_KEY)
                .contentType("application/json").content(json(body));
    }

    private static Map<String, Object> sent(int rowVersion) {
        Map<String, Object> body = new HashMap<>();
        body.put("result", "SENT");
        body.put("notification_row_version", rowVersion);
        return body;
    }

    private static Map<String, Object> failed(int rowVersion, boolean retryable, String reason) {
        Map<String, Object> body = new HashMap<>();
        body.put("result", "FAILED");
        body.put("retryable", retryable);
        body.put("failure_reason", reason);
        body.put("notification_row_version", rowVersion);
        return body;
    }

    private String statusOf(long id) {
        return jdbc.queryForObject("select notification_status from notifications where notification_id = ?",
                String.class, id);
    }

    private int attemptsOf(long id) {
        return jdbc.queryForObject("select notification_attempt_count from notifications where notification_id = ?",
                Integer.class, id);
    }

    private JsonNode auditDetail(long id, String action) {
        List<String> details = new ArrayList<>(jdbc.queryForList("""
                select audit_event_redacted_detail::text from audit_events
                where audit_event_action = ? and audit_event_target_type = 'NOTIFICATION' and audit_event_target_key = ?
                order by audit_event_id desc
                """, String.class, action, String.valueOf(id)));
        assertThat(details).isNotEmpty();
        return jsonMapper.readTree(details.get(0));
    }

    private String auditReason(long id, String action) {
        return auditDetail(id, action).at("/failure_reason").asString();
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
