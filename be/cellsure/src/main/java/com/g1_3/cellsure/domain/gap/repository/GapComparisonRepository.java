package com.g1_3.cellsure.domain.gap.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.gap.entity.GapComparison;

public interface GapComparisonRepository extends JpaRepository<GapComparison, Long> {

    List<GapComparison> findByCurrentParseRunIdOrderByIdAsc(Long currentParseRunId);
}
