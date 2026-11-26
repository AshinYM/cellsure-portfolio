package com.g1_3.cellsure.global.auth;

import java.io.IOException;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/**
 * 삭제된 사용자의 기존 세션을 다음 요청부터 401로 끊는다(API-AUTH-07, CELL-199).
 * 세션에는 사용자 ID만 들어 있어, 사용자가 지워져도 세션은 살아 있다. 요청마다 기본키로 한 번 확인하고,
 * 없으면 세션을 무효화한다. 로그인 경로는 다시 로그인할 수 있도록 확인하지 않는다.
 */
class DeletedUserSessionFilter extends OncePerRequestFilter {

    private final AppUserRepository users;
    private final JsonMapper jsonMapper;

    DeletedUserSessionFilter(AppUserRepository users, JsonMapper jsonMapper) {
        this.users = users;
        this.jsonMapper = jsonMapper;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return request.getRequestURI().startsWith(SecurityConfig.AUTH_BASE + "/");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication != null && authentication.getPrincipal() instanceof AuthenticatedUser user
                && !users.existsById(user.appUserId())) {
            HttpSession session = request.getSession(false);
            if (session != null) {
                session.invalidate();
            }
            SecurityContextHolder.clearContext();
            SecurityConfig.writeError(response, jsonMapper, ErrorCode.UNAUTHENTICATED,
                    "삭제된 계정입니다. 다시 로그인해 주세요.");
            return;
        }
        chain.doFilter(request, response);
    }
}
