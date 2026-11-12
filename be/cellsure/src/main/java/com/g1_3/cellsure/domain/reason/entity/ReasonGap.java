package com.g1_3.cellsure.domain.reason.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/** 소명 개정 하나가 설명하는 갭 셀(ERD reason_gaps). 개정마다 새로 만든다. */
@Entity
@Immutable
@Table(name = "reason_gaps")
public class ReasonGap {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "reason_gap_id")
    private Long id;

    @Column(name = "reason_revision_id", nullable = false)
    private Long reasonRevisionId;

    @Column(name = "gap_cell_id", nullable = false)
    private Long gapCellId;

    protected ReasonGap() {
    }

    public static ReasonGap of(Long reasonRevisionId, Long gapCellId) {
        ReasonGap link = new ReasonGap();
        link.reasonRevisionId = reasonRevisionId;
        link.gapCellId = gapCellId;
        return link;
    }

    public Long getId() {
        return id;
    }

    public Long getReasonRevisionId() {
        return reasonRevisionId;
    }

    public Long getGapCellId() {
        return gapCellId;
    }
}
