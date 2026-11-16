package com.g1_3.cellsure.domain.reason.entity;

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

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 소명·소명 정리본의 개정(ERD reason_revisions). 내용은 덮어쓰지 않고 새 개정으로만 바꾼다.
 * 제출 시각만 나중에 채워지므로 row_version을 둔다(ERD README 9장).
 */
@Entity
@Table(name = "reason_revisions")
public class ReasonRevision {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "reason_revision_id")
    private Long id;

    @Column(name = "gap_reason_id", nullable = false, updatable = false)
    private Long gapReasonId;

    @Column(name = "reason_revision_revision_no", nullable = false, updatable = false)
    private int revisionNo;

    @Enumerated(EnumType.STRING)
    @Column(name = "reason_revision_reason_kind", nullable = false, updatable = false)
    private ReasonKind reasonKind;

    /** 정리본이 참고한 원문 개정. 원문이면 NULL */
    @Column(name = "based_on_reason_revision_id", updatable = false)
    private Long basedOnReasonRevisionId;

    @Column(name = "reason_revision_content", nullable = false, updatable = false)
    private String content;

    /** 개정 작성자 */
    @Column(name = "app_user_id", nullable = false, updatable = false)
    private Long appUserId;

    @Column(name = "reason_revision_written_at", nullable = false, updatable = false)
    private OffsetDateTime writtenAt;

    @Column(name = "reason_revision_submitted_at")
    private OffsetDateTime submittedAt;

    @Column(name = "reason_revision_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "reason_revision_row_version", nullable = false)
    private int rowVersion;

    protected ReasonRevision() {
    }

    /** 조직 담당자의 소명 원문 개정 */
    public static ReasonRevision original(Long gapReasonId, int revisionNo, String content, Long appUserId,
            OffsetDateTime now) {
        ReasonRevision revision = new ReasonRevision();
        revision.gapReasonId = gapReasonId;
        revision.revisionNo = revisionNo;
        revision.reasonKind = ReasonKind.ORIGINAL;
        revision.content = content;
        revision.appUserId = appUserId;
        revision.writtenAt = now;
        revision.updatedAt = now;
        // JPA INSERT는 DB 기본값 대신 필드 값을 넣으므로 명세대로 1부터 시작한다.
        revision.rowVersion = 1;
        return revision;
    }

    /** 경영기획의 소명 정리본 개정. 참고한 원문 개정을 가리키고 셀 연결은 만들지 않는다(원문 연결 보존). */
    public static ReasonRevision planning(Long gapReasonId, int revisionNo, Long basedOnReasonRevisionId,
            String content, Long appUserId, OffsetDateTime now) {
        ReasonRevision revision = original(gapReasonId, revisionNo, content, appUserId, now);
        revision.reasonKind = ReasonKind.PLANNING;
        revision.basedOnReasonRevisionId = basedOnReasonRevisionId;
        return revision;
    }

    /** 검토 요청에 실은 시각. 한 번만 기록한다. */
    public void markSubmitted(OffsetDateTime now) {
        if (submittedAt != null) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 제출한 소명 개정입니다: " + id);
        }
        submittedAt = now;
        updatedAt = now;
    }

    public boolean isSubmitted() {
        return submittedAt != null;
    }

    public boolean isOriginal() {
        return reasonKind == ReasonKind.ORIGINAL;
    }

    public Long getId() {
        return id;
    }

    public Long getGapReasonId() {
        return gapReasonId;
    }

    public int getRevisionNo() {
        return revisionNo;
    }

    public ReasonKind getReasonKind() {
        return reasonKind;
    }

    public Long getBasedOnReasonRevisionId() {
        return basedOnReasonRevisionId;
    }

    public String getContent() {
        return content;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public OffsetDateTime getWrittenAt() {
        return writtenAt;
    }

    public OffsetDateTime getSubmittedAt() {
        return submittedAt;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
