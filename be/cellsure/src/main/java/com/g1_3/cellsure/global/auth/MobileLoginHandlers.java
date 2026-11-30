package com.g1_3.cellsure.global.auth;

import java.io.IOException;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.security.web.authentication.AuthenticationFailureHandler;
import org.springframework.security.web.authentication.AuthenticationSuccessHandler;
import org.springframework.security.web.authentication.SimpleUrlAuthenticationFailureHandler;
import org.springframework.security.web.authentication.SimpleUrlAuthenticationSuccessHandler;

import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;

/**
 * Google 로그인 뒤 어디로 돌아갈지(CELL-216). 앱이 시작한 로그인(GET /api/v1/auth/mobile/start가 세션에 표시)이면
 * 일회용 코드를 앱 딥링크로 넘기고, 아니면 웹 FE로 돌아간다(기존과 같다). 돌아갈 곳은 고정 값이라 외부 주소로 새지 않는다.
 */
public final class MobileLoginHandlers {

    /** 세션에 남기는 표시. 로그인 시작과 끝이 같은 브라우저 세션이다. */
    public static final String SESSION_FLAG = "cellsure.mobile-login";
    public static final String APP_REDIRECT = "cellsure://auth";

    private MobileLoginHandlers() {
    }

    static AuthenticationSuccessHandler success(ObjectProvider<MobileAuthService> mobileAuth, String webTarget) {
        SimpleUrlAuthenticationSuccessHandler web = new SimpleUrlAuthenticationSuccessHandler(webTarget);
        web.setAlwaysUseDefaultTargetUrl(true);
        return (request, response, authentication) -> {
            MobileAuthService service = mobileAuth.getIfAvailable();
            if (service != null && takeFlag(request)
                    && authentication.getPrincipal() instanceof AuthenticatedUser user) {
                redirect(response, APP_REDIRECT + "?code=" + service.issueCode(user.appUserId()));
                return;
            }
            web.onAuthenticationSuccess(request, response, authentication);
        };
    }

    static AuthenticationFailureHandler failure(String webTarget) {
        SimpleUrlAuthenticationFailureHandler web = new SimpleUrlAuthenticationFailureHandler(webTarget);
        return (request, response, exception) -> {
            if (takeFlag(request)) {
                redirect(response, APP_REDIRECT + "?error=login_failed");
                return;
            }
            web.onAuthenticationFailure(request, response, exception);
        };
    }

    private static boolean takeFlag(HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        if (session == null || session.getAttribute(SESSION_FLAG) == null) {
            return false;
        }
        session.removeAttribute(SESSION_FLAG);
        return true;
    }

    private static void redirect(HttpServletResponse response, String location) throws IOException {
        response.setStatus(HttpServletResponse.SC_FOUND);
        response.setHeader("Location", location);
        response.setHeader("Cache-Control", "no-store");
    }
}
