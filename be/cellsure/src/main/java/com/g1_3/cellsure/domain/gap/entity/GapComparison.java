package com.g1_3.cellsure.domain.gap.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import org.hibernate.annotations.Immutable;

/** 한 번의 갭 비교 실행(ERD gap_comparisons). 새 제출 실행과 기준 실행을 고정해 둔 불변 기록이다. */
@Entity
@Immutable
@Table(name = "gap_comparisons")
public class GapComparison {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "gap_comparison_id")
    private Long id;

    @Column(name = "cycle_target_id", nullable = false)
    private Long cycleTargetId;

    @Column(name = "current_parse_run_id", nullable = false)
    private Long currentParseRunId;

    @Column(name = "baseline_parse_run_id", nullable = false)
    private Long baselineParseRunId;

    @Enumerated(EnumType.STRING)
    @Column(name = "gap_comparison_comparison_kind", nullable = false)
    private ComparisonKind comparisonKind;

    @Column(name = "gap_comparison_engine_version", nullable = false)
    private String engineVersion;

    @Column(name = "gap_comparison_created_at", nullable = false)
    private OffsetDateTime createdAt;

    protected GapComparison() {
    }

    public static GapComparison create(Long cycleTargetId, Long currentParseRunId, Long baselineParseRunId,
            ComparisonKind comparisonKind, String engineVersion, OffsetDateTime now) {
        GapComparison comparison = new GapComparison();
        comparison.cycleTargetId = cycleTargetId;
        comparison.currentParseRunId = currentParseRunId;
        comparison.baselineParseRunId = baselineParseRunId;
        comparison.comparisonKind = comparisonKind;
        comparison.engineVersion = engineVersion;
        comparison.createdAt = now;
        return comparison;
    }

    public Long getId() {
        return id;
    }

    public Long getCycleTargetId() {
        return cycleTargetId;
    }

    public Long getCurrentParseRunId() {
        return currentParseRunId;
    }

    public Long getBaselineParseRunId() {
        return baselineParseRunId;
    }

    public ComparisonKind getComparisonKind() {
        return comparisonKind;
    }

    public String getEngineVersion() {
        return engineVersion;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }
}
