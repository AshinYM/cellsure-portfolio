package com.g1_3.cellsure.domain.reason.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.reason.entity.ReasonGap;

public interface ReasonGapRepository extends JpaRepository<ReasonGap, Long> {

    List<ReasonGap> findByReasonRevisionIdInOrderByIdAsc(Collection<Long> reasonRevisionIds);
}
