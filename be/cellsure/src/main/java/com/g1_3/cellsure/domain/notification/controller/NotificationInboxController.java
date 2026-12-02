package com.g1_3.cellsure.domain.notification.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.notification.dto.InboxDtos;
import com.g1_3.cellsure.domain.notification.service.NotificationInboxService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

/** 받는 사람용 알림함. API ID·OpenAPI는 PM 반영 대기(12/1). 계약은 FE #563 InboxItem. */
@RestController
@RequestMapping("/api/v1/notifications/inbox")
public class NotificationInboxController {

    private final NotificationInboxService service;

    public NotificationInboxController(NotificationInboxService service) {
        this.service = service;
    }

    /** 내가 받은 Ping·리마인드·반려 알림, 최신순. 쪽 나눔 없이 전부 준다(next_cursor는 null). */
    @GetMapping
    public ApiResponse<List<InboxDtos.Item>> inbox(
            @RequestParam(name = "unread_only", required = false, defaultValue = "false") boolean unreadOnly,
            @CurrentUserId Long userId) {
        return ApiResponse.page(service.inbox(userId, unreadOnly), null);
    }

    /** 조직 방 하나를 읽음 처리. 이미 다 읽었으면 read_count 0. */
    @PostMapping("/read")
    public ApiResponse<InboxDtos.ReadResult> read(@RequestBody(required = false) InboxDtos.ReadRequest request,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(service.readRoom(userId, request));
    }
}
