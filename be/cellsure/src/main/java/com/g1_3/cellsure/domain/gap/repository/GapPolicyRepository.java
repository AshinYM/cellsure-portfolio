package com.g1_3.cellsure.domain.gap.repository;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;

/**
 * 갭 기준 개정(ERD gap_policies). 추가만 하고 고치지 않는다(API-GP-03).
 * SQL은 resources/mapper/gap/GapPolicyRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface GapPolicyRepository {

    record NewGapPolicy(int revisionNo, BigDecimal rateThreshold, BigDecimal amountThreshold,
            String thresholdOperator, String exceptionRulesJson, String pingRulesJson, long appUserId,
            OffsetDateTime createdAt) {
    }

    Optional<GapPolicyResponse> findPolicy(@Param("id") long gapPolicyId);

    Optional<GapPolicyResponse> findLatestPolicy();

    /** revisionNo보다 새 개정 중 가장 최근 것 */
    Optional<GapPolicyResponse> findLatestPolicyAfter(@Param("revisionNo") int revisionNo);

    /** 같은 번호가 동시에 들어오면 UNIQUE(gap_policy_revision_no)가 DuplicateKeyException을 낸다. */
    long insert(@Param("policy") NewGapPolicy policy);
}
