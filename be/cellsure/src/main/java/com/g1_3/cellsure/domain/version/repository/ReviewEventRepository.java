package com.g1_3.cellsure.domain.version.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.version.entity.ReviewEvent;

public interface ReviewEventRepository extends JpaRepository<ReviewEvent, Long> {

    List<ReviewEvent> findByDocumentVersionIdInOrderByIdAsc(Collection<Long> documentVersionIds);

    List<ReviewEvent> findByDocumentVersionIdOrderByIdAsc(Long documentVersionId);
}
