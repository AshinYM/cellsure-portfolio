package com.g1_3.cellsure.global.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;

import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;

class WebLoginReturnTest {
    @SuppressWarnings("unchecked")
    private final ObjectProvider<MobileAuthService> mobile = mock(ObjectProvider.class);

    @Test
    void 로그인_시작에_넘긴_경로로_성공_후_돌아가고_세션에서_지운다() throws Exception {
        MockHttpServletRequest request = start("/agent?proposal=42#detail");
        assertThat(succeed(request)).isEqualTo("/agent?proposal=42#detail");
        assertThat(succeed(request)).isEqualTo("/");
    }

    @Test
    void 외부_주소와_스킴_백슬래시_제어문자_인코딩_우회는_루트로_돌아간다() throws Exception {
        for (String target : List.of("https://evil.example", "//evil.example", "javascript:alert(1)",
                "/\\evil.example", "/%5cevil.example", "/%2fevil.example", "/%0d%0aLocation:evil", "relative", "/bad%", "\n//evil")) {
            assertThat(succeed(start(target))).as(target).isEqualTo("/");
        }
    }

    @Test
    void 로그인_실패_후_재시도도_원래_경로를_유지한다() throws Exception {
        MockHttpServletRequest request = start("/aggregates?account=test");
        MockHttpServletResponse response = new MockHttpServletResponse();
        MobileLoginHandlers.failure("/?login=failed").onAuthenticationFailure(request, response,
                new org.springframework.security.oauth2.core.OAuth2AuthenticationException("denied"));
        assertThat(response.getRedirectedUrl()).isEqualTo("/?login=failed&return_to=%2Faggregates%3Faccount%3Dtest");
    }

    private MockHttpServletRequest start(String target) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/v1/auth/google");
        request.setSession(new MockHttpSession());
        request.setParameter("return_to", target);
        new WebLoginRedirectFilter().doFilter(request, new MockHttpServletResponse(), (req, res) -> {});
        return request;
    }

    private String succeed(MockHttpServletRequest request) throws Exception {
        MockHttpServletResponse response = new MockHttpServletResponse();
        MobileLoginHandlers.success(mobile, "/").onAuthenticationSuccess(request, response,
                new UsernamePasswordAuthenticationToken("web", ""));
        return response.getHeader("Location");
    }
}
