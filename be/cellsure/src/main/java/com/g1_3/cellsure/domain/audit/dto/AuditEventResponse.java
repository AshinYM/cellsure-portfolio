package com.g1_3.cellsure.domain.audit.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;

/** API 명세 공통 스키마 AuditEvent. 상세는 물리 구조 미결(D-18)이라 늘 null이다. */
public record AuditEventResponse(
        Long auditEventId,
        Long appUserId,
        String auditEventAction,
        String auditEventTargetType,
        String auditEventTargetKey,
        Object auditEventRedactedDetail,
        OffsetDateTime auditEventOccurredAt) {

    public static AuditEventResponse from(AuditEvent event) {
        return new AuditEventResponse(event.getId(), event.getAppUserId(), event.getAction(), event.getTargetType(),
                event.getTargetKey(), null, event.getOccurredAt());
    }
}
