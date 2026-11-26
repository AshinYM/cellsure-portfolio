package com.g1_3.cellsure.domain.notification.dto;

/**
 * 보낸 결과(API-NT-05). result는 SENT 또는 FAILED. retryable을 빼면 다시 보낼 수 있는 실패로 본다.
 * failure_reason은 감사 기록에만 남는다. 비밀값·개인정보·금액을 넣지 않는다(중계기 책임, 11/26 PM).
 */
public record NotificationDeliveryResultRequest(String result, Boolean retryable, String providerMessageId,
        String failureReason, Integer notificationRowVersion) {
}
