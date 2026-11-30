package com.g1_3.cellsure.global.auth;

import java.io.IOException;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

import org.springframework.web.filter.OncePerRequestFilter;

/** UI-01: Google로 나가기 전에 같은 출처의 복귀 경로만 세션에 보관한다. */
final class WebLoginRedirectFilter extends OncePerRequestFilter {
    private static final String SESSION_TARGET = "cellsure.web-login-target";

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        if (request.getRequestURI().equals(SecurityConfig.AUTH_BASE + "/google")) {
            request.getSession(true).setAttribute(SESSION_TARGET, safeTarget(request.getParameter("return_to")));
            if (request.getParameter("return_to") != null) {
                request.getSession().removeAttribute(MobileLoginHandlers.SESSION_FLAG);
            }
        }
        chain.doFilter(request, response);
    }

    static String takeTarget(HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        if (session == null) {
            return "/";
        }
        Object target = session.getAttribute(SESSION_TARGET);
        session.removeAttribute(SESSION_TARGET);
        return safeTarget(target instanceof String text ? text : null);
    }

    static String safeTarget(String target) {
        if (target == null) {
            return "/";
        }
        try {
            URI uri = URI.create(target);
            String decoded = URLDecoder.decode(target, StandardCharsets.UTF_8);
            if (!target.startsWith("/") || target.startsWith("//") || decoded.startsWith("//")
                    || uri.isAbsolute() || uri.getRawAuthority() != null || decoded.indexOf('\\') >= 0
                    || decoded.codePoints().anyMatch(Character::isISOControl)) {
                return "/";
            }
            return target;
        } catch (IllegalArgumentException error) {
            return "/";
        }
    }
}
