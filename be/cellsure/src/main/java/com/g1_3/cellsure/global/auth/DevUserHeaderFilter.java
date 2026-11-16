package com.g1_3.cellsure.global.auth;

import java.io.IOException;
import java.util.List;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 개발·테스트 전용: Google 설정 없이 X-User-Id 헤더의 사용자로 인증한다.
 * cellsure.auth.dev-user-header=true일 때만 SecurityConfig가 체인에 넣는다. 운영에서 켜면 누구나 아무 사용자로 접근할 수 있다.
 */
class DevUserHeaderFilter extends OncePerRequestFilter {

    static final String HEADER = "X-User-Id";

    record DevUser(long appUserId) implements AuthenticatedUser {
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String value = request.getHeader(HEADER);
        if (value != null && SecurityContextHolder.getContext().getAuthentication() == null) {
            try {
                DevUser user = new DevUser(Long.parseLong(value.strip()));
                SecurityContextHolder.getContext().setAuthentication(
                        UsernamePasswordAuthenticationToken.authenticated(user, null, List.of()));
            } catch (NumberFormatException e) {
                // 숫자가 아니면 인증하지 않고 넘긴다. 이후 401이 된다.
            }
        }
        chain.doFilter(request, response);
    }
}
