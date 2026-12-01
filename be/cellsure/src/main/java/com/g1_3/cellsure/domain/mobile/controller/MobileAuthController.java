package com.g1_3.cellsure.domain.mobile.controller;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.mobile.dto.MobileRequests;
import com.g1_3.cellsure.domain.mobile.dto.MobileTokenResponse;
import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;
import com.g1_3.cellsure.global.auth.MobileLoginHandlers;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

/**
 * 앱 로그인(API-MO-01~04, CELL-216). 로그인 경로(/api/v1/auth/**)라 인증 없이 열려 있다.
 * 1. 앱이 시스템 브라우저로 GET /auth/mobile/start를 연다 → 웹과 같은 Google 로그인
 * 2. 성공하면 BE가 cellsure://auth?code=… 로 돌려보낸다(MobileLoginHandlers)
 * 3. 앱이 POST /auth/mobile/token {code}로 앱 토큰을 받는다. 이후 Authorization: Bearer
 */
@RestController
@RequestMapping("/api/v1/auth/mobile")
public class MobileAuthController {

    static final String GOOGLE_LOGIN = "/api/v1/auth/google";

    private final MobileAuthService service;
    private final boolean devUserHeader;

    public MobileAuthController(MobileAuthService service,
            @Value("${cellsure.auth.dev-user-header:false}") boolean devUserHeader) {
        this.service = service;
        this.devUserHeader = devUserHeader;
    }

    /** API-MO-01. 앱이 시작한 로그인이라고 세션에 표시하고 Google 로그인으로 보낸다. */
    @GetMapping("/start")
    public void start(HttpServletRequest request, HttpServletResponse response) {
        request.getSession(true).setAttribute(MobileLoginHandlers.SESSION_FLAG, Boolean.TRUE);
        response.setStatus(HttpServletResponse.SC_FOUND);
        response.setHeader("Location", GOOGLE_LOGIN);
    }

    /** API-MO-02. 일회용 코드 → 앱 토큰 */
    @PostMapping("/token")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<MobileTokenResponse> exchange(@RequestBody(required = false) MobileRequests.Exchange request) {
        return ApiResponse.ok(service.exchange(request == null ? null : request.code()));
    }

    /** API-MO-03. 로그아웃: 이 앱 세션을 끊고 기기 등록을 지운다 */
    @DeleteMapping("/token")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void logout() {
        long sessionId = ServicePrincipals.mobileSession()
                .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHENTICATED, "앱 로그인이 아닙니다."));
        service.logout(sessionId);
    }

    /** API-MO-04. 개발 전용(cellsure.auth.dev-user-header=true일 때만). Google 없이 그 사용자로. 꺼져 있으면 404 */
    @PostMapping("/dev-token")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<MobileTokenResponse> devToken(@RequestBody(required = false) MobileRequests.DevToken request) {
        if (!devUserHeader) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        }
        return ApiResponse.ok(service.devToken(request == null ? null : request.appUserId()));
    }
}
