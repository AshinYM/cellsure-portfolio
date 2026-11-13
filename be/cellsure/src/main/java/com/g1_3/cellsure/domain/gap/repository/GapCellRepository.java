package com.g1_3.cellsure.domain.gap.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.gap.entity.GapCell;

public interface GapCellRepository extends JpaRepository<GapCell, Long> {

    List<GapCell> findByGapComparisonIdInOrderByIdAsc(Collection<Long> gapComparisonIds);
}
