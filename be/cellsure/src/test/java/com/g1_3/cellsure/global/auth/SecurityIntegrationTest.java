package com.g1_3.cellsure.global.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.allOf;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.startsWith;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.cookie;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

/** 실제 보안 설정(개발용 헤더 꺼짐)으로 로그인 경로·401·CSRF·로그인 사용자 인식을 확인한다. */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class SecurityIntegrationTest {

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void 로그인하지_않은_API_요청은_로그인_화면으로_보내지_않고_401_JSON이다() throws Exception {
        mockMvc.perform(get("/api/v1/me"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"));
    }

    @Test
    void 운영_설정에서는_개발용_X_User_Id_헤더로_로그인할_수_없다() throws Exception {
        long userId = insertUser("sub-header", "PLANNER");

        mockMvc.perform(get("/api/v1/me").header("X-User-Id", String.valueOf(userId)))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 서비스_키_설정이_없으면_서비스_헤더로_로그인할_수_없다() throws Exception {
        long userId = insertUser("sub-no-service", "PLANNER");

        mockMvc.perform(get("/api/v1/me").header("X-Service-Key", "test-service-key")
                        .header("X-On-Behalf-Of", String.valueOf(userId)))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 로그인_시작은_state를_붙여_Google로_보낸다() throws Exception {
        mockMvc.perform(get("/api/v1/auth/google"))
                .andExpect(status().isFound())
                .andExpect(header().string("Location", allOf(
                        startsWith("https://accounts.google.com/"),
                        containsString("state="),
                        containsString("redirect_uri=http://localhost/api/v1/auth/google/callback"))));
    }

    @Test
    void 로그인_시작은_Google_계정_선택_화면을_띄운다() throws Exception {
        // 한 브라우저에서 조직 담당자·경영기획 계정을 바꿔 들어가야 한다(CELL-170 캠퍼스 검증)
        mockMvc.perform(get("/api/v1/auth/google"))
                .andExpect(status().isFound())
                .andExpect(header().string("Location", containsString("prompt=select_account")));
    }

    @Test
    void 로그인한_사용자는_세션의_사용자로_API를_부른다() throws Exception {
        long userId = insertUser("sub-me", "ORG_MEMBER");

        mockMvc.perform(get("/api/v1/me").with(loggedIn(userId)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.app_user_id").value(String.valueOf(userId)));
    }

    @Test
    void 역할_미지정_계정도_자기_정보는_볼_수_있다() throws Exception {
        long userId = insertUser("sub-none", "UNASSIGNED");

        mockMvc.perform(get("/api/v1/me").with(loggedIn(userId)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.app_user_role").value("UNASSIGNED"));
    }

    @Test
    void Spring_기본_로그인_화면은_열지_않는다() throws Exception {
        mockMvc.perform(get("/login"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 새_계정의_역할_기본값은_역할_미지정이다() {
        String role = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name)
                values ('sub-default', 'd@example.com', 'd') returning app_user_role
                """, String.class);

        assertThat(role).isEqualTo("UNASSIGNED");
    }

    @Test
    void 변경_요청은_CSRF_토큰이_없으면_403_JSON이다() throws Exception {
        long userId = insertUser("sub-csrf", "PLANNER");

        mockMvc.perform(put("/api/v1/users/" + userId + "/assignment").with(loggedIn(userId))
                        .contentType("application/json").content("{}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
        mockMvc.perform(put("/api/v1/users/" + userId + "/assignment").with(loggedIn(userId)).with(csrf())
                        .contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void 로그아웃하면_세션을_끊고_세션_쿠키를_지운_뒤_200_JSON이다() throws Exception {
        long userId = insertUser("sub-logout", "PLANNER");
        MockHttpSession session = new MockHttpSession();

        mockMvc.perform(post("/api/v1/auth/logout").session(session).with(loggedIn(userId)).with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(cookie().maxAge("JSESSIONID", 0));

        assertThat(session.isInvalid()).isTrue();
    }

    @Test
    void 로그아웃도_CSRF_토큰이_없으면_403_JSON이고_세션은_유지된다() throws Exception {
        long userId = insertUser("sub-logout-csrf", "PLANNER");
        MockHttpSession session = new MockHttpSession();

        mockMvc.perform(post("/api/v1/auth/logout").session(session).with(loggedIn(userId)))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));

        assertThat(session.isInvalid()).isFalse();
    }

    @Test
    void 로그인하지_않은_상태의_로그아웃도_200이다() throws Exception {
        mockMvc.perform(post("/api/v1/auth/logout").with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true));
    }

    @Test
    void 로그아웃은_GET으로_부를_수_없다() throws Exception {
        long userId = insertUser("sub-logout-get", "PLANNER");
        MockHttpSession session = new MockHttpSession();

        mockMvc.perform(get("/api/v1/auth/logout").session(session).with(loggedIn(userId)));

        assertThat(session.isInvalid()).isFalse();
    }

    @Test
    void Google로_이동하기_전에_검증한_복귀_경로를_세션에_보관한다() throws Exception {
        MockHttpSession session = new MockHttpSession();
        mockMvc.perform(get("/api/v1/auth/google").session(session).param("return_to", "/agent?proposal=42"))
                .andExpect(status().isFound());
        assertThat(session.getAttribute("cellsure.web-login-target")).isEqualTo("/agent?proposal=42");
        mockMvc.perform(get("/api/v1/auth/google").session(session).param("return_to", "//evil.example"))
                .andExpect(status().isFound());
        assertThat(session.getAttribute("cellsure.web-login-target")).isEqualTo("/");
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
