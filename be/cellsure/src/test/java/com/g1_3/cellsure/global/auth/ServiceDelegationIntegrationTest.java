package com.g1_3.cellsure.global.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

/**
 * CELL-198: 서비스 계정 대리 인증. 실제 보안 설정(개발용 헤더 꺼짐)에 시험용 서비스 키 하나만 등록한다.
 * 키 해시는 "test-service-key"의 SHA-256이다(시험 전용 값).
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class ServiceDelegationIntegrationTest {

    static final String KEY = "test-service-key";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void 등록된_서비스_키로_대신할_사용자의_권한으로_조회한다() throws Exception {
        long userId = insertUser("sub-svc-ok", "ORG_MEMBER", true);

        mockMvc.perform(get("/api/v1/me").header("X-Service-Key", KEY).header("X-On-Behalf-Of", userId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.app_user_id").value(String.valueOf(userId)))
                .andExpect(jsonPath("$.data.user.app_user_role").value("ORG_MEMBER"));
    }

    @Test
    void 대신하는_사용자의_권한을_넘지_않는다() throws Exception {
        long member = insertUser("sub-svc-member", "ORG_MEMBER", true);

        // 사용자·배정 목록은 경영기획 전용이다. 서비스 키가 있어도 부서 담당자로는 못 본다.
        mockMvc.perform(get("/api/v1/users").header("X-Service-Key", KEY).header("X-On-Behalf-Of", member))
                .andExpect(status().isForbidden());
    }

    @Test
    void 키가_틀리면_다른_인증으로_넘어가지_않고_401이다() throws Exception {
        long userId = insertUser("sub-svc-badkey", "PLANNER", true);

        mockMvc.perform(get("/api/v1/me").header("X-Service-Key", "wrong-key").header("X-On-Behalf-Of", userId))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"))
                .andExpect(jsonPath("$.error.message").value("서비스 키가 올바르지 않습니다."));
    }

    @Test
    void 대신할_사용자가_없거나_비활성이면_401이다() throws Exception {
        long inactive = insertUser("sub-svc-inactive", "PLANNER", false);

        for (String onBehalfOf : new String[] {null, "abc", "999999999", String.valueOf(inactive)}) {
            var request = get("/api/v1/me").header("X-Service-Key", KEY);
            if (onBehalfOf != null) {
                request = request.header("X-On-Behalf-Of", onBehalfOf);
            }
            mockMvc.perform(request)
                    .andExpect(status().isUnauthorized())
                    .andExpect(jsonPath("$.error.message").value("대신할 사용자가 없거나 비활성입니다."));
        }
    }

    @Test
    void 서비스_계정은_쓰기를_할_수_없다() throws Exception {
        long planner = insertUser("sub-svc-write", "PLANNER", true);

        // CSRF 토큰까지 갖춰도 쓰기는 막는다. AX의 확정은 사람이 자기 로그인으로 한다.
        mockMvc.perform(put("/api/v1/users/" + planner + "/assignment").with(csrf())
                        .header("X-Service-Key", KEY).header("X-On-Behalf-Of", planner)
                        .contentType("application/json").content("{}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("서비스 계정은 조회만 할 수 있습니다."));
    }

    @Test
    void 키_설정_형식이_틀리면_시작하지_않는다() {
        assertThatThrownBy(() -> ServiceDelegationFilter.parseKeys("ax-mcp:not-a-hash"))
                .isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> ServiceDelegationFilter.parseKeys("b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a"))
                .isInstanceOf(IllegalStateException.class);
        assertThat(ServiceDelegationFilter.parseKeys("")).isEmpty();
        assertThat(ServiceDelegationFilter.parseKeys(" a:" + "0".repeat(64) + " , b:" + "F".repeat(64))).containsOnlyKeys("a", "b");
    }

    private long insertUser(String subject, String role, boolean active) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role,
                                       app_user_active)
                values (?, ?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role, active);
    }
}
