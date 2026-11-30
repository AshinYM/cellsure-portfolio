package com.g1_3.cellsure.domain.notification.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResponse;
import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResultRequest;
import com.g1_3.cellsure.domain.notification.service.NotificationRelayService;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

/**
 * AX 알림 중계기 전용(CELL-205, API-NT-04·05). 알림 전용 서비스 키만 들어온다(ServiceDelegationFilter, SecurityConfig).
 * 여기서도 한 번 더 확인한다.
 */
@RestController
@RequestMapping("/api/v1/notifications")
public class NotificationRelayController {

    private final NotificationRelayService service;

    public NotificationRelayController(NotificationRelayService service) {
        this.service = service;
    }

    /** API-NT-04 보낼 알림 가져가기 */
    @GetMapping("/outbox")
    public ApiResponse<List<NotificationDeliveryResponse>> outbox(
            @RequestParam(name = "limit", required = false) Integer limit) {
        return ApiResponse.page(service.outbox(relay(), limit), null);
    }

    /** API-NT-05 보낸 결과 기록 */
    @PostMapping("/{notificationId}/delivery")
    public ApiResponse<NotificationDeliveryResponse> delivery(@PathVariable Long notificationId,
            @RequestBody NotificationDeliveryResultRequest request) {
        return ApiResponse.ok(service.record(relay(), notificationId, request));
    }

    private static String relay() {
        return ServicePrincipals.notificationRelay()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "알림 전용 서비스 키만 쓸 수 있습니다."));
    }
}
