package com.g1_3.cellsure.domain.mobile.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Clock;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Optional;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.mobile.dto.MobileTokenResponse;
import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository;
import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository.ActiveSession;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 앱 로그인(CELL-216). Google은 앱 안 WebView 로그인을 막아서, 시스템 브라우저로 웹과 같은 Google 로그인을 한 뒤
 * BE가 일회용 코드를 앱 딥링크(cellsure://auth?code=)로 넘기고, 앱이 그 코드를 앱 토큰으로 바꾼다.
 * - 코드: 2분, 한 번만. 토큰: 30일. 둘 다 SHA-256 hex만 저장한다(DB가 새도 토큰을 쓸 수 없게)
 * - 앱 토큰은 Authorization: Bearer로 보낸다. 쿠키가 아니므로 CSRF 대상이 아니다
 * - 로그아웃하면 세션을 끊고 그 세션의 푸시 기기를 지운다
 */
@Service
public class MobileAuthService {

    public static final String TOKEN_PREFIX = "csm_";
    static final Duration CODE_TTL = Duration.ofMinutes(2);
    static final Duration TOKEN_TTL = Duration.ofDays(30);

    private static final SecureRandom RANDOM = new SecureRandom();

    private final MobileAuthRepository repository;
    private final UserQueryService userQueryService;
    private final Clock clock;

    public MobileAuthService(MobileAuthRepository repository, UserQueryService userQueryService, Clock clock) {
        this.repository = repository;
        this.userQueryService = userQueryService;
        this.clock = clock;
    }

    /** Google 로그인에 성공한 사용자에게 일회용 코드를 만든다. 앱 딥링크로 넘긴다. */
    @Transactional
    public String issueCode(long appUserId) {
        String code = randomToken("");
        repository.insertCode(sha256Hex(code), appUserId, OffsetDateTime.now(clock).plus(CODE_TTL));
        return code;
    }

    /** 코드를 앱 토큰으로 바꾼다. 틀리거나 이미 썼거나 만료됐으면 401. */
    @Transactional
    public MobileTokenResponse exchange(String code) {
        if (code == null || code.isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "code가 필요합니다.");
        }
        long appUserId = repository.useCode(sha256Hex(code.strip()), OffsetDateTime.now(clock))
                .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHENTICATED,
                        "로그인 코드가 맞지 않거나 만료됐습니다. 다시 로그인해 주세요."));
        return newSession(appUserId);
    }

    /** 개발 전용(cellsure.auth.dev-user-header=true): Google 없이 그 사용자의 앱 토큰을 만든다. */
    @Transactional
    public MobileTokenResponse devToken(Long appUserId) {
        if (appUserId == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "app_user_id가 필요합니다.");
        }
        userQueryService.requireActiveUser(appUserId);
        return newSession(appUserId);
    }

    /** 필터가 부른다. 살아 있는 세션이면 사용자와 세션 ID. */
    public Optional<ActiveSession> authenticate(String token) {
        if (token == null || !token.startsWith(TOKEN_PREFIX)) {
            return Optional.empty();
        }
        return repository.touchSession(sha256Hex(token), OffsetDateTime.now(clock));
    }

    @Transactional
    public void logout(long mobileSessionId) {
        repository.deleteDevicesOfSession(mobileSessionId);
        repository.revokeSession(mobileSessionId, OffsetDateTime.now(clock));
    }

    private MobileTokenResponse newSession(long appUserId) {
        String token = randomToken(TOKEN_PREFIX);
        OffsetDateTime expiresAt = OffsetDateTime.now(clock).plus(TOKEN_TTL);
        repository.insertSession(appUserId, sha256Hex(token), expiresAt);
        return new MobileTokenResponse(token, expiresAt, appUserId);
    }

    private static String randomToken(String prefix) {
        byte[] bytes = new byte[32];
        RANDOM.nextBytes(bytes);
        return prefix + Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    static String sha256Hex(String value) {
        try {
            return HexFormat.of().formatHex(
                    MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
