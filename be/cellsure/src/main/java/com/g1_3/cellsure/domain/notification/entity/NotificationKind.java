package com.g1_3.cellsure.domain.notification.entity;

/** 알림 종류. ERD 설계 코드이며 확정 enum이 아니다(D-04). */
public enum NotificationKind {
    PING,
    REMINDER,
    REJECTED,
    /** Agent 제안이 생겨 확정할 사람에게 알린다(PingPong 계약 D, 11/27 PM) */
    AGENT_PROPOSAL,
    /** 조직이 검토를 요청해(SUBMIT) 경영기획 검토 큐에 들어왔다. 활성 경영기획 전원에게 직접 알린다(12/4) */
    REVIEW_REQUESTED
}
