package com.g1_3.cellsure.domain.user.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/**
 * 사용자의 담당 조직 배정(ERD organization_members). 사용자·조직 한 쌍에 한 행이다.
 * 배정 해제는 행을 지우지 않고 active=false로 남긴다.
 */
@Entity
@Table(name = "organization_members")
public class OrganizationMember {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "organization_member_id")
    private Long id;

    @Column(name = "organization_id", nullable = false, updatable = false)
    private Long organizationId;

    @Column(name = "app_user_id", nullable = false, updatable = false)
    private Long appUserId;

    @Enumerated(EnumType.STRING)
    @Column(name = "organization_member_responsibility", nullable = false)
    private MemberResponsibility responsibility;

    @Column(name = "organization_member_receive_ping", nullable = false)
    private boolean receivePing;

    @Column(name = "organization_member_active", nullable = false)
    private boolean active;

    @Column(name = "organization_member_assigned_at", nullable = false, updatable = false)
    private OffsetDateTime assignedAt;

    @Column(name = "organization_member_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "organization_member_row_version", nullable = false)
    private int rowVersion;

    protected OrganizationMember() {
    }

    /** Ping 수신은 DB 기본값과 같이 켜 둔다. 수신 설정 변경은 changeReceivePing(API-NT-03)이 한다. */
    public static OrganizationMember create(Long organizationId, Long appUserId,
            MemberResponsibility responsibility, boolean active, OffsetDateTime now) {
        OrganizationMember member = new OrganizationMember();
        member.organizationId = organizationId;
        member.appUserId = appUserId;
        member.responsibility = responsibility;
        member.receivePing = true;
        member.active = active;
        member.assignedAt = now;
        member.updatedAt = now;
        // Hibernate는 0부터 세므로 DB 기본값(1)과 맞춘다.
        member.rowVersion = 1;
        return member;
    }

    /** Ping 수신 여부(API-NT-03). 그대로면 아무것도 바꾸지 않는다(row_version도 그대로). */
    public void changeReceivePing(boolean newReceivePing, OffsetDateTime now) {
        if (receivePing == newReceivePing) {
            return;
        }
        receivePing = newReceivePing;
        updatedAt = now;
    }

    /** 책임 구분·활성 여부가 그대로면 아무것도 바꾸지 않는다(row_version도 그대로). */
    public void change(MemberResponsibility newResponsibility, boolean newActive, OffsetDateTime now) {
        if (responsibility == newResponsibility && active == newActive) {
            return;
        }
        responsibility = newResponsibility;
        active = newActive;
        updatedAt = now;
    }

    public Long getId() {
        return id;
    }

    public Long getOrganizationId() {
        return organizationId;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public MemberResponsibility getResponsibility() {
        return responsibility;
    }

    public boolean isReceivePing() {
        return receivePing;
    }

    public boolean isActive() {
        return active;
    }

    public OffsetDateTime getAssignedAt() {
        return assignedAt;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
