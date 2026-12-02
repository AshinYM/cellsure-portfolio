package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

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

import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.global.auth.CellsureOidcUser;

/**
 * 받는 사람용 알림함(12/1 PM 결정: 조직별 방, 읽기 전용, 로그인 때 모달. FE #563 InboxItem 계약).
 * 내 배정(organization_members.app_user_id)으로 받은 PING·REMINDER·REJECTED만, 예정 시각이 지난 것만 최신순으로 준다.
 * 실제 DB, 시험마다 롤백.
 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class NotificationInboxIntegrationTest {

    static final String INBOX = "/api/v1/notifications/inbox";
    static final String READ = "/api/v1/notifications/inbox/read";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    NotificationService notificationService;

    long planner;
    long me;
    long other;
    long organizationA;
    long organizationB;
    long myMemberA;
    long myMemberB;
    long otherMemberA;
    long version;

    @BeforeEach
    void setUp() {
        planner = user("sub-ib-planner", "PLANNER");
        me = user("sub-ib-me", "ORG_MEMBER");
        other = user("sub-ib-other", "ORG_MEMBER");
        organizationA = organization("IT-IB-A", "시험영업팀");
        organizationB = organization("IT-IB-B", "시험지원팀");
        myMemberA = member(organizationA, me, true);
        myMemberB = member(organizationB, me, false);   // 지금은 비활성 배정이어도 이미 받은 알림은 보인다
        otherMemberA = member(organizationA, other, true);
        version = version(organizationA, me);
    }

    @Test
    void 내가_받은_핑_리마인드_반려만_최신순으로_준다() throws Exception {
        long rejected = notification(myMemberA, version, "REJECTED", null, rejectEvent("근거가 부족합니다"), "1 hour");
        long reminder = notification(myMemberA, version, "REMINDER", null, null, "2 hours");
        long ping = notification(myMemberA, version, "PING", planner, null, "3 hours");
        long inactive = notification(myMemberB, null, "PING", null, null, "4 hours");
        notification(otherMemberA, version, "PING", planner, null, "1 hour");     // 다른 사람이 받은 것
        notification(myMemberA, version, "PING", planner, null, "-1 hour");       // 아직 예정 시각 전
        proposalNotificationTo(me);                                               // Agent 제안 알림은 뺀다

        mockMvc.perform(get(INBOX).with(loggedIn(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(4))
                .andExpect(jsonPath("$.data[0].notification_id").value(String.valueOf(rejected)))
                .andExpect(jsonPath("$.data[1].notification_id").value(String.valueOf(reminder)))
                .andExpect(jsonPath("$.data[2].notification_id").value(String.valueOf(ping)))
                .andExpect(jsonPath("$.data[3].notification_id").value(String.valueOf(inactive)))
                .andExpect(jsonPath("$.meta.next_cursor").doesNotExist())
                // 반려: 원장·버전과 반려 코멘트, 보낸 사람 없음
                .andExpect(jsonPath("$.data[0].notification_kind").value("REJECTED"))
                .andExpect(jsonPath("$.data[0].organization_id").value(String.valueOf(organizationA)))
                .andExpect(jsonPath("$.data[0].organization_name").value("시험영업팀"))
                .andExpect(jsonPath("$.data[0].document_version_id").value(String.valueOf(version)))
                .andExpect(jsonPath("$.data[0].ledger_name").value("11월 실적"))
                .andExpect(jsonPath("$.data[0].document_version_version_no").value(3))
                .andExpect(jsonPath("$.data[0].sender_display_name").doesNotExist())
                .andExpect(jsonPath("$.data[0].review_event_review_comment").value("근거가 부족합니다"))
                .andExpect(jsonPath("$.data[0].notification_scheduled_at").exists())
                .andExpect(jsonPath("$.data[0].notification_read_at").doesNotExist())
                // 리마인드: 자동이라 보낸 사람 없음, 반려가 아니라 코멘트 없음
                .andExpect(jsonPath("$.data[1].notification_kind").value("REMINDER"))
                .andExpect(jsonPath("$.data[1].sender_display_name").doesNotExist())
                .andExpect(jsonPath("$.data[1].review_event_review_comment").doesNotExist())
                // 수동 핑: 보낸 경영기획 이름
                .andExpect(jsonPath("$.data[2].notification_kind").value("PING"))
                .andExpect(jsonPath("$.data[2].sender_display_name").value("sub-ib-planner"))
                // 버전 없는 알림(회차 리마인드 등)은 원장·버전이 null
                .andExpect(jsonPath("$.data[3].organization_name").value("시험지원팀"))
                .andExpect(jsonPath("$.data[3].document_version_id").doesNotExist())
                .andExpect(jsonPath("$.data[3].ledger_name").doesNotExist())
                .andExpect(jsonPath("$.data[3].document_version_version_no").doesNotExist());
    }

    @Test
    void 같은_버전의_두_반려를_각각_알리고_같은_사건의_재요청은_중복하지_않는다() throws Exception {
        var target = new NotificationTarget(version, organizationA);
        long first = rejectEvent("첫 번째 반려 사유");
        long second = rejectEvent("두 번째 반려 사유");
        OffsetDateTime now = OffsetDateTime.now();
        notificationService.request(target, NotificationKind.REJECTED, planner, first, null, now.minusHours(2));
        notificationService.request(target, NotificationKind.REJECTED, planner, second, null, now.minusHours(1));
        notificationService.request(target, NotificationKind.REJECTED, planner, second, null, now);

        mockMvc.perform(get(INBOX).with(loggedIn(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(2))
                .andExpect(jsonPath("$.data[0].review_event_review_comment").value("두 번째 반려 사유"))
                .andExpect(jsonPath("$.data[1].review_event_review_comment").value("첫 번째 반려 사유"));
    }

    @Test
    void 안_읽은_것만_달라고_하면_읽은_알림은_뺀다() throws Exception {
        long read = notification(myMemberA, version, "PING", planner, null, "2 hours");
        long unread = notification(myMemberA, version, "REMINDER", null, null, "1 hour");
        jdbc.update("update notifications set notification_read_at = now() where notification_id = ?", read);

        mockMvc.perform(get(INBOX).param("unread_only", "true").with(loggedIn(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(1))
                .andExpect(jsonPath("$.data[0].notification_id").value(String.valueOf(unread)));
        mockMvc.perform(get(INBOX).param("unread_only", "false").with(loggedIn(me)))
                .andExpect(jsonPath("$.data.length()").value(2))
                .andExpect(jsonPath("$.data[1].notification_read_at").exists());
    }

    @Test
    void 조직_방을_읽으면_그_조직에서_내가_받은_안_읽은_알림만_읽음이_된다() throws Exception {
        long first = notification(myMemberA, version, "PING", planner, null, "2 hours");
        long second = notification(myMemberA, version, "REMINDER", null, null, "1 hour");
        long otherRoom = notification(myMemberB, null, "PING", null, null, "1 hour");
        long othersPing = notification(otherMemberA, version, "PING", planner, null, "1 hour");
        long future = notification(myMemberA, version, "PING", planner, null, "-1 hour");

        readRoom(organizationA).andExpect(status().isOk()).andExpect(jsonPath("$.data.read_count").value(2));

        assertThat(readAt(first)).isNotNull();
        assertThat(readAt(second)).isNotNull();
        assertThat(readAt(otherRoom)).isNull();
        assertThat(readAt(othersPing)).isNull();
        assertThat(readAt(future)).isNull();
        // 다시 눌러도 이미 읽은 건 세지 않는다
        readRoom(organizationA).andExpect(jsonPath("$.data.read_count").value(0));
    }

    @Test
    void 내가_배정되지_않은_조직은_읽음_처리할_것이_없다() throws Exception {
        long organizationC = organization("IT-IB-C", "남의팀");

        readRoom(organizationC).andExpect(status().isOk()).andExpect(jsonPath("$.data.read_count").value(0));
    }

    @Test
    void organization_id가_없거나_틀리면_400() throws Exception {
        mockMvc.perform(post(READ).with(loggedIn(me)).with(csrf()).contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        mockMvc.perform(post(READ).with(loggedIn(me)).with(csrf()).contentType("application/json")
                        .content("{\"organization_id\":\"abc\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void 로그인하지_않으면_401() throws Exception {
        mockMvc.perform(get(INBOX)).andExpect(status().isUnauthorized());
    }

    // ---- 준비 -----------------------------------------------------------------

    private org.springframework.test.web.servlet.ResultActions readRoom(long organizationId) throws Exception {
        return mockMvc.perform(post(READ).with(loggedIn(me)).with(csrf()).contentType("application/json")
                .content("{\"organization_id\":\"" + organizationId + "\"}"));
    }

    private Object readAt(long notificationId) {
        return jdbc.queryForObject("select notification_read_at from notifications where notification_id = ?",
                Object.class, notificationId);
    }

    /** ago: 예정 시각이 지금보다 얼마나 전인지("2 hours"). 음수면 아직 오지 않은 알림. */
    private long notification(long organizationMember, Long documentVersion, String kind, Long sender,
            Long reviewEvent, String ago) {
        return jdbc.queryForObject("""
                insert into notifications (document_version_id, organization_member_id, review_event_id, app_user_id,
                    notification_kind, notification_idempotency_key, notification_status, notification_scheduled_at)
                values (?, ?, ?, ?, ?, ?, 'PENDING', now() - cast(? as interval)) returning notification_id
                """, Long.class, documentVersion, organizationMember, reviewEvent, sender, kind,
                "it-ib-" + UUID.randomUUID(), ago);
    }

    private void proposalNotificationTo(long recipient) {
        jdbc.update("""
                insert into notifications (recipient_app_user_id, notification_kind, notification_idempotency_key,
                    notification_status, notification_scheduled_at)
                values (?, 'AGENT_PROPOSAL', ?, 'PENDING', now() - interval '1 hour')
                """, recipient, "it-ib-" + UUID.randomUUID());
    }

    private long rejectEvent(String comment) {
        return jdbc.queryForObject("""
                insert into review_events (document_version_id, review_event_action, review_event_from_status,
                    review_event_to_status, review_event_review_comment, app_user_id)
                values (?, 'REJECT', 'PENDING_REVIEW', 'REJECTED', ?, ?) returning review_event_id
                """, Long.class, version, comment, planner);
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

    private long member(long organization, long user, boolean active) {
        return jdbc.queryForObject("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_active)
                values (?, ?, 'PRIMARY', ?) returning organization_member_id
                """, Long.class, organization, user, active);
    }

    private long version(long organization, long author) {
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-IB', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, '11월 실적') returning ledger_id
                """, Long.class, organization, template);
        long asset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'ib.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/ib-" + organization + ".xlsx", author);
        return jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, 3, '', 'REJECTED', ?) returning document_version_id
                """, Long.class, ledger, asset, author);
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }
}
