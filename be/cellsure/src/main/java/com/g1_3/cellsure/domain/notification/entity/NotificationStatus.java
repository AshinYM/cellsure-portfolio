package com.g1_3.cellsure.domain.notification.entity;

/** 발송 상태. 요청 수락(PENDING)과 실제 발송(SENT)을 구분한다. ERD 설계 코드이며 확정 enum이 아니다(D-04). */
public enum NotificationStatus {
    PENDING,
    SENDING,
    SENT,
    FAILED
}
