package com.g1_3.cellsure.domain.version.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.version.entity.ReviewReason;

public interface ReviewReasonRepository extends JpaRepository<ReviewReason, Long> {

    List<ReviewReason> findByReviewEventIdInOrderByIdAsc(Collection<Long> reviewEventIds);
}
