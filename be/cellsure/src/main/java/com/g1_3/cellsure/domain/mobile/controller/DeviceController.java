package com.g1_3.cellsure.domain.mobile.controller;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.mobile.dto.MobileRequests;
import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 푸시 받을 기기(API-MO-05·06, CELL-216). 앱 로그인에서만 쓴다. 기기는 그 앱 세션에 묶인다.
 * 웹 세션·서비스 키로는 403이다(웹은 푸시가 없다).
 */
@RestController
@RequestMapping("/api/v1/devices/current")
public class DeviceController {

    static final int MAX_TOKEN = 4096;

    private final MobileAuthRepository repository;
    private final Clock clock;

    public DeviceController(MobileAuthRepository repository, Clock clock) {
        this.repository = repository;
        this.clock = clock;
    }

    /** API-MO-05. 이 기기의 푸시 토큰을 등록(같은 토큰이면 바꿈) */
    @PutMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void register(@RequestBody(required = false) MobileRequests.Device request, @CurrentUserId Long userId) {
        long sessionId = requireMobile();
        if (request == null || request.pushToken() == null || request.pushToken().isBlank()
                || request.pushToken().length() > MAX_TOKEN) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "push_token이 필요합니다(최대 " + MAX_TOKEN + "자).");
        }
        String platform = request.platform() == null ? "ANDROID" : request.platform();
        if (!"ANDROID".equals(platform)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "platform은 ANDROID만 됩니다.");
        }
        repository.upsertDevice(sessionId, userId, request.pushToken().strip(), platform, OffsetDateTime.now(clock));
    }

    /** API-MO-06. 이 앱 세션의 기기 등록을 지운다(알림 끄기) */
    @DeleteMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void unregister() {
        repository.deleteDevicesOfSession(requireMobile());
    }

    private static long requireMobile() {
        return ServicePrincipals.mobileSession()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "기기 등록은 앱 로그인에서만 합니다."));
    }
}
