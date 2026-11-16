package com.g1_3.cellsure.domain.notification.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.notification.dto.NotificationResponse;
import com.g1_3.cellsure.domain.notification.dto.PingRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsResponse;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.notification.service.PingService;
import com.g1_3.cellsure.domain.notification.service.PingSettingsService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1")
public class PingController {

    private final PingService pingService;
    private final PingSettingsService pingSettingsService;

    public PingController(PingService pingService, PingSettingsService pingSettingsService) {
        this.pingService = pingService;
        this.pingSettingsService = pingSettingsService;
    }

    /** API-NT-01 책임 정·부 수동 Ping. 새로 만든 알림이 없으면(모두 이미 받음) 기존 알림과 200을 돌려준다. */
    @PostMapping("/pings")
    public ResponseEntity<ApiResponse<List<NotificationResponse>>> ping(@RequestBody PingRequest request,
            @CurrentUserId Long userId) {
        if (request.documentVersionId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "document_version_id는 필수입니다.");
        }
        Requested requested = pingService.ping(request.documentVersionId(), userId);
        List<NotificationResponse> body = requested.notifications().stream().map(NotificationResponse::from).toList();
        return ResponseEntity.status(requested.created() ? HttpStatus.CREATED : HttpStatus.OK)
                .body(ApiResponse.page(body, null));
    }

    /** API-NT-02 Ping 수신자·리마인드·이력 조회 */
    @GetMapping("/ping-settings")
    public ApiResponse<PingSettingsResponse> settings(@RequestParam(name = "collection_cycle_id") Long collectionCycleId,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(pingSettingsService.settings(collectionCycleId, userId));
    }

    /** API-NT-03 Ping 수신·리마인드 설정 저장 */
    @PutMapping("/ping-settings")
    public ApiResponse<PingSettingsResponse> saveSettings(
            @RequestParam(name = "collection_cycle_id") Long collectionCycleId,
            @RequestBody PingSettingsRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(pingSettingsService.save(collectionCycleId, userId, request));
    }
}
