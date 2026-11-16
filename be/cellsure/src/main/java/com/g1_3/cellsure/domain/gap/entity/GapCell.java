package com.g1_3.cellsure.domain.gap.entity;

import java.math.BigDecimal;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

import com.g1_3.cellsure.domain.gap.service.GapCellDraft;

/** 셀 단위 갭(ERD gap_cells). 소명(reason_gaps)과 Ping이 이 행을 가리킨다. */
@Entity
@Immutable
@Table(name = "gap_cells")
public class GapCell {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "gap_cell_id")
    private Long id;

    @Column(name = "gap_comparison_id", nullable = false)
    private Long gapComparisonId;

    /** 새로 생긴 줄이면 NULL */
    @Column(name = "baseline_cell_value_id")
    private Long baselineCellValueId;

    /** 없어진 줄이면 NULL */
    @Column(name = "current_cell_value_id")
    private Long currentCellValueId;

    @Column(name = "gap_cell_match_key", nullable = false)
    private String matchKey;

    @Enumerated(EnumType.STRING)
    @Column(name = "gap_cell_change_kind", nullable = false)
    private ChangeKind changeKind;

    @Column(name = "gap_cell_delta_value")
    private BigDecimal deltaValue;

    /** 기준이 0 이하이거나 줄이 생기거나 없어졌으면 NULL */
    @Column(name = "gap_cell_delta_rate")
    private BigDecimal deltaRate;

    @Column(name = "gap_cell_exceeds_threshold", nullable = false)
    private boolean exceedsThreshold;

    protected GapCell() {
    }

    public static GapCell of(Long gapComparisonId, GapCellDraft draft) {
        GapCell cell = new GapCell();
        cell.gapComparisonId = gapComparisonId;
        cell.baselineCellValueId = draft.baselineCellValueId();
        cell.currentCellValueId = draft.currentCellValueId();
        cell.matchKey = draft.matchKey();
        cell.changeKind = draft.changeKind();
        cell.deltaValue = draft.deltaValue();
        cell.deltaRate = draft.deltaRate();
        cell.exceedsThreshold = draft.exceedsThreshold();
        return cell;
    }

    public Long getId() {
        return id;
    }

    public Long getGapComparisonId() {
        return gapComparisonId;
    }

    public Long getBaselineCellValueId() {
        return baselineCellValueId;
    }

    public Long getCurrentCellValueId() {
        return currentCellValueId;
    }

    public String getMatchKey() {
        return matchKey;
    }

    public ChangeKind getChangeKind() {
        return changeKind;
    }

    public BigDecimal getDeltaValue() {
        return deltaValue;
    }

    public BigDecimal getDeltaRate() {
        return deltaRate;
    }

    public boolean isExceedsThreshold() {
        return exceedsThreshold;
    }
}
