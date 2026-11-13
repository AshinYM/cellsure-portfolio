package com.g1_3.cellsure.domain.audit.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 업로드·판단·설정 변경 감사 기록(ERD audit_events, FR-M8-06). 추가만 하고 고치지 않는다.
 * audit_event_redacted_detail은 물리 구조가 미결(TBD(D-18))이라 매핑하지 않고 NULL로 둔다.
 */
@Entity
@Table(name = "audit_events")
public class AuditEvent {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "audit_event_id")
    private Long id;

    /** 행위자. 시스템이 남긴 기록이면 NULL */
    @Column(name = "app_user_id", updatable = false)
    private Long appUserId;

    @Column(name = "audit_event_action", nullable = false, updatable = false)
    private String action;

    @Column(name = "audit_event_target_type", nullable = false, updatable = false)
    private String targetType;

    /** 대상 식별 문자열. FK가 아니다 */
    @Column(name = "audit_event_target_key", nullable = false, updatable = false)
    private String targetKey;

    @Column(name = "audit_event_occurred_at", nullable = false, updatable = false)
    private OffsetDateTime occurredAt;

    protected AuditEvent() {
    }

    public static AuditEvent record(Long appUserId, String action, String targetType, String targetKey,
            OffsetDateTime now) {
        AuditEvent event = new AuditEvent();
        event.appUserId = appUserId;
        event.action = action;
        event.targetType = targetType;
        event.targetKey = targetKey;
        event.occurredAt = now;
        return event;
    }

    public Long getId() {
        return id;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public String getAction() {
        return action;
    }

    public String getTargetType() {
        return targetType;
    }

    public String getTargetKey() {
        return targetKey;
    }

    public OffsetDateTime getOccurredAt() {
        return occurredAt;
    }
}
