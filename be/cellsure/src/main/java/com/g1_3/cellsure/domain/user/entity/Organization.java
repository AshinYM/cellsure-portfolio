package com.g1_3.cellsure.domain.user.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/** 제출 조직·회사(ERD organizations). 이 작업에서는 읽기만 한다. */
@Entity
@Table(name = "organizations")
public class Organization {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "organization_id")
    private Long id;

    /** 이름과 독립된 내부 키 */
    @Column(name = "organization_key", nullable = false)
    private String key;

    /** TEAM 또는 COMPANY. 확정 enum 아님 TBD(D-04) */
    @Column(name = "organization_kind", nullable = false)
    private String kind;

    @Column(name = "organization_name", nullable = false)
    private String name;

    @Column(name = "organization_active", nullable = false)
    private boolean active;

    @Column(name = "organization_created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Column(name = "organization_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "organization_row_version", nullable = false)
    private int rowVersion;

    protected Organization() {
    }

    public Long getId() {
        return id;
    }

    public String getKey() {
        return key;
    }

    public String getKind() {
        return kind;
    }

    public String getName() {
        return name;
    }

    public boolean isActive() {
        return active;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
