package com.g1_3.cellsure.global.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * CELL-216: 앱 로그인. 시스템 브라우저 Google 로그인 → 일회용 코드 딥링크 → 앱 토큰(Bearer).
 * Google 응답은 만들 수 없어서, 로그인 성공 뒤 처리(MobileLoginHandlers)를 직접 부르고 나머지는 실제 보안 설정으로 본다.
 * 실제 DB, 시험마다 롤백. 알림 중계 키(notify-relay, "test-relay-key")로 기기 토큰이 나가는지도 본다.
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "notify-relay:fad8d25ead4b7045be174f6ca3eacafe9b80a0b4adda71e9b4b0db2dbb42d5c5",
        "cellsure.auth.notification-services=notify-relay"})
@AutoConfigureMockMvc
@Transactional
class MobileAuthIntegrationTest {

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    JsonMapper jsonMapper;

    @Autowired
    ObjectProvider<MobileAuthService> mobileAuth;

    long user;

    @BeforeEach
    void setUp() {
        user = insertUser("sub-mo-user", "PLANNER");
    }

    // ---- 로그인 흐름 -------------------------------------------------------------

    @Test
    void 앱이_시작한_로그인은_Google로_보내고_성공하면_코드를_앱_딥링크로() throws Exception {
        MockHttpSession session = new MockHttpSession();
        mockMvc.perform(get("/api/v1/auth/mobile/start").session(session))
                .andExpect(status().isFound())
                .andExpect(header().string("Location", "/api/v1/auth/google"));
        assertThat(session.getAttribute(MobileLoginHandlers.SESSION_FLAG)).isEqualTo(Boolean.TRUE);

        String location = succeed(session);
        assertThat(location).startsWith("cellsure://auth?code=");
        assertThat(session.getAttribute(MobileLoginHandlers.SESSION_FLAG)).isNull();   // 다음 웹 로그인에 남지 않는다

        JsonNode token = exchange(location.substring("cellsure://auth?code=".length()));
        assertThat(token.get("mobile_token").asString()).startsWith("csm_");
        assertThat(token.get("app_user_id").asLong()).isEqualTo(user);
        // 토큰은 해시만 남는다
        String stored = jdbc.queryForObject("select mobile_session_token_hash from mobile_sessions where app_user_id = ?",
                String.class, user);
        assertThat(stored).hasSize(64).isNotEqualTo(token.get("mobile_token").asString());
    }

    @Test
    void 웹_로그인은_예전처럼_FE로_돌아가고_실패는_앱이면_앱으로() throws Exception {
        assertThat(succeed(new MockHttpSession())).isEqualTo("/");

        MockHttpSession app = new MockHttpSession();
        app.setAttribute(MobileLoginHandlers.SESSION_FLAG, Boolean.TRUE);
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.setSession(app);
        MockHttpServletResponse response = new MockHttpServletResponse();
        MobileLoginHandlers.failure("/?login=failed").onAuthenticationFailure(request, response,
                new OAuth2AuthenticationException("denied"));
        assertThat(response.getHeader("Location")).isEqualTo("cellsure://auth?error=login_failed");
    }

    @Test
    void 코드는_한_번만_만료_전에만() throws Exception {
        MockHttpSession session = new MockHttpSession();
        session.setAttribute(MobileLoginHandlers.SESSION_FLAG, Boolean.TRUE);
        String code = succeed(session).substring("cellsure://auth?code=".length());
        exchange(code);
        mockMvc.perform(post("/api/v1/auth/mobile/token").contentType("application/json")
                        .content(json(Map.of("code", code))))
                .andExpect(status().isUnauthorized());

        String expired = mobileAuth.getObject().issueCode(user);
        jdbc.update("update mobile_login_codes set mobile_login_code_expires_at = now() - interval '1 second'");
        mockMvc.perform(post("/api/v1/auth/mobile/token").contentType("application/json")
                        .content(json(Map.of("code", expired))))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(post("/api/v1/auth/mobile/token").contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
    }

    // ---- 앱 토큰 ------------------------------------------------------------------

    @Test
    void 앱_토큰은_사람_로그인과_같고_CSRF_없이_쓴다() throws Exception {
        String token = token();
        mockMvc.perform(get("/api/v1/me").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.app_user_id").value(String.valueOf(user)));
        // 쓰기도 CSRF 토큰 없이(쿠키가 아니라 헤더 인증). 확정처럼 사람만 하는 일은 서비스가 아니라 통과해 404(제안 없음)까지 간다
        mockMvc.perform(post("/api/v1/agent-proposals/999999999/discard").header("Authorization", "Bearer " + token))
                .andExpect(status().isNotFound());
        // 틀린 토큰은 다른 인증으로 넘어가지 않고 401
        mockMvc.perform(get("/api/v1/me").header("Authorization", "Bearer csm_wrong"))
                .andExpect(status().isUnauthorized());
        // 비활성 사용자는 401
        jdbc.update("update app_users set app_user_active = false where app_user_id = ?", user);
        mockMvc.perform(get("/api/v1/me").header("Authorization", "Bearer " + token))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 기기는_앱_로그인에서만_등록하고_로그아웃하면_토큰과_기기가_함께_끝난다() throws Exception {
        String token = token();
        String bearer = "Bearer " + token;
        mockMvc.perform(put("/api/v1/devices/current").header("Authorization", bearer).contentType("application/json")
                        .content(json(Map.of("push_token", "fcm-1", "platform", "ANDROID"))))
                .andExpect(status().isNoContent());
        // 같은 토큰을 다시 등록해도 한 줄
        mockMvc.perform(put("/api/v1/devices/current").header("Authorization", bearer).contentType("application/json")
                        .content(json(Map.of("push_token", "fcm-1"))))
                .andExpect(status().isNoContent());
        assertThat(devices()).isEqualTo(1);
        // 웹 세션·iOS·빈 토큰은 안 된다
        mockMvc.perform(put("/api/v1/devices/current").with(loggedIn(user)).with(
                        org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf())
                        .contentType("application/json").content(json(Map.of("push_token", "fcm-2"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(put("/api/v1/devices/current").header("Authorization", bearer).contentType("application/json")
                        .content(json(Map.of("push_token", "fcm-3", "platform", "IOS"))))
                .andExpect(status().isBadRequest());
        mockMvc.perform(put("/api/v1/devices/current").header("Authorization", bearer).contentType("application/json")
                        .content("{}"))
                .andExpect(status().isBadRequest());

        mockMvc.perform(delete("/api/v1/auth/mobile/token").header("Authorization", bearer))
                .andExpect(status().isNoContent());
        assertThat(devices()).isZero();
        mockMvc.perform(get("/api/v1/me").header("Authorization", bearer)).andExpect(status().isUnauthorized());
    }

    @Test
    void 알림_중계기는_받는_사람의_살아_있는_기기_토큰을_함께_받는다() throws Exception {
        jdbc.update("update notifications set notification_status = 'SENT' where notification_status in ('PENDING', 'SENDING')");
        String bearer = "Bearer " + token();
        mockMvc.perform(put("/api/v1/devices/current").header("Authorization", bearer).contentType("application/json")
                        .content(json(Map.of("push_token", "fcm-relay"))))
                .andExpect(status().isNoContent());
        long other = insertUser("sub-mo-other", "PLANNER");
        notification(user, 1);
        notification(other, 2);

        JsonNode items = jsonMapper.readTree(mockMvc.perform(get("/api/v1/notifications/outbox")
                        .header("X-Service-Key", "test-relay-key"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString()).get("data");
        assertThat(items).hasSize(2);
        for (JsonNode item : items) {
            JsonNode tokens = item.get("recipient").get("push_tokens");
            if (item.get("recipient").get("app_user_id").asLong() == user) {
                assertThat(tokens.get(0).asString()).isEqualTo("fcm-relay");
            } else {
                assertThat(tokens).isEmpty();
            }
        }
    }

    @Test
    void 개발용_토큰은_개발_헤더가_꺼져_있으면_없다() throws Exception {
        mockMvc.perform(post("/api/v1/auth/mobile/dev-token").contentType("application/json")
                        .content(json(Map.of("app_user_id", user))))
                .andExpect(status().isNotFound());
    }

    // ---- 도우미 ------------------------------------------------------------------

    /** Google 로그인에 성공했다고 치고 성공 처리를 부른다. 돌려보낸 주소 */
    private String succeed(MockHttpSession session) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.setSession(session);
        MockHttpServletResponse response = new MockHttpServletResponse();
        MobileLoginHandlers.success(mobileAuth, "/").onAuthenticationSuccess(request, response, oidc(user));
        return response.getHeader("Location") != null ? response.getHeader("Location") : response.getRedirectedUrl();
    }

    private JsonNode exchange(String code) throws Exception {
        String body = mockMvc.perform(post("/api/v1/auth/mobile/token").contentType("application/json")
                        .content(json(Map.of("code", code))))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return jsonMapper.readTree(body).get("data");
    }

    private String token() throws Exception {
        return exchange(mobileAuth.getObject().issueCode(user)).get("mobile_token").asString();
    }

    private int devices() {
        return jdbc.queryForObject("select count(*) from mobile_devices where app_user_id = ?", Integer.class, user);
    }

    private void notification(long recipient, int key) {
        jdbc.update("""
                insert into notifications (recipient_app_user_id, notification_kind, notification_idempotency_key,
                    notification_status, notification_scheduled_at)
                values (?, 'AGENT_PROPOSAL', ?, 'PENDING', now() - interval '1 second')
                """, recipient, "it-mo-" + key);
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

    private static OAuth2AuthenticationToken oidc(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        return new OAuth2AuthenticationToken(new CellsureOidcUser(appUserId, List.of(), idToken, null), List.of(), "google");
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        return authentication(oidc(appUserId));
    }
}
