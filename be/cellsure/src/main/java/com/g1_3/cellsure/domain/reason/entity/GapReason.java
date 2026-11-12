package com.g1_3.cellsure.domain.reason.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/** 소명 묶음(ERD gap_reasons). 내용과 연결 셀은 개정(reason_revisions)에 둔다. */
@Entity
@Immutable
@Table(name = "gap_reasons")
public class GapReason {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "gap_reason_id")
    private Long id;

    @Column(name = "document_version_id", nullable = false)
    private Long documentVersionId;

    /** 최초 작성자 */
    @Column(name = "app_user_id", nullable = false)
    private Long appUserId;

    @Column(name = "gap_reason_created_at", nullable = false)
    private OffsetDateTime createdAt;

    protected GapReason() {
    }

    public static GapReason create(Long documentVersionId, Long appUserId, OffsetDateTime now) {
        GapReason reason = new GapReason();
        reason.documentVersionId = documentVersionId;
        reason.appUserId = appUserId;
        reason.createdAt = now;
        return reason;
    }

    public Long getId() {
        return id;
    }

    public Long getDocumentVersionId() {
        return documentVersionId;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }
}
