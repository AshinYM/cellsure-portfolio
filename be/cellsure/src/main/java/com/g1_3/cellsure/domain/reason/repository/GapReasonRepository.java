package com.g1_3.cellsure.domain.reason.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.reason.entity.GapReason;

public interface GapReasonRepository extends JpaRepository<GapReason, Long> {

    List<GapReason> findByDocumentVersionIdOrderByIdAsc(Long documentVersionId);

    List<GapReason> findByDocumentVersionIdInOrderByIdAsc(Collection<Long> documentVersionIds);
}
