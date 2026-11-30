package com.g1_3.cellsure.global.auth;

import java.io.IOException;
import java.util.List;
import java.util.Optional;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository.ActiveSession;
import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/**
 * 앱 토큰 인증(CELL-216). Authorization: Bearer csm_… 이면 그 앱 세션의 사용자로 인증한다.
 * 사람 로그인과 같은 권한이다(서비스가 아니다). 확정·버리기처럼 사람만 하는 일도 된다.
 * 토큰을 보냈는데 맞지 않거나 끊긴 세션이면 다른 인증으로 넘어가지 않고 401이다(앱이 다시 로그인하게).
 */
class MobileTokenFilter extends OncePerRequestFilter {

    static final String HEADER = "Authorization";
    static final String BEARER = "Bearer ";

    private final MobileAuthService mobileAuthService;
    private final JsonMapper jsonMapper;

    MobileTokenFilter(MobileAuthService mobileAuthService, JsonMapper jsonMapper) {
        this.mobileAuthService = mobileAuthService;
        this.jsonMapper = jsonMapper;
    }

    /** 앱 토큰 요청인지. CSRF 제외(SecurityConfig)와 같은 기준이다. */
    static boolean isMobileTokenRequest(HttpServletRequest request) {
        String value = request.getHeader(HEADER);
        return value != null && value.startsWith(BEARER + MobileAuthService.TOKEN_PREFIX);
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        if (!isMobileTokenRequest(request) || SecurityContextHolder.getContext().getAuthentication() != null) {
            chain.doFilter(request, response);
            return;
        }
        Optional<ActiveSession> session = mobileAuthService.authenticate(
                request.getHeader(HEADER).substring(BEARER.length()).strip());
        if (session.isEmpty()) {
            SecurityConfig.writeError(response, jsonMapper, ErrorCode.UNAUTHENTICATED,
                    "앱 로그인이 끝났습니다. 다시 로그인해 주세요.");
            return;
        }
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new MobileUser(session.get().appUserId(), session.get().mobileSessionId()), null, List.of()));
        chain.doFilter(request, response);
    }
}
