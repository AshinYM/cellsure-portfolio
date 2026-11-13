package com.g1_3.cellsure.domain.reason.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;

public interface ReasonRevisionRepository extends JpaRepository<ReasonRevision, Long> {

    List<ReasonRevision> findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(Collection<Long> gapReasonIds);
}
